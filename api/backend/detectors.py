"""ClickHouse anomaly detectors behind the "Found by AI" cases.

Each detector is one SQL statement run inside ClickHouse plus a thin function that
turns its rows into findings. A finding is a plain dict:

    detector          stable id, e.g. "low_lock_battery"
    rule_id           "detector.<detector>"
    key               dedupe key, identical on every run for the same problem
    scope             "unit" or "building"
    unit_id, unit_name, building, building_id, city
    reservation_ids   reservations the problem touches (may be empty)
    urgency           "Urgent" | "High" | "Medium" | "Low"
    title             short board-card title
    summary           one or two sentences for staff
    facts             [[label, value], ...] the exact numbers and times the SQL found
    related_case_ids  open cases grouped by the building detector (else empty)

"Now" is always the snapshot moment passed in, never the wall clock.
"""
import argparse
import json

# Units, buildings, properties and cities are one hierarchy linked by pms_id/parent.
_PLACE = '''
    JOIN properties AS b ON b.pms_id = u.parent
    JOIN properties AS p ON p.pms_id = b.parent
    JOIN properties AS c ON c.pms_id = p.parent
'''

# Lindenhof has two buildings with no name of their own; their notes start with
# "Front building (Vorderhaus): ...", which is the name staff use.
_BUILDING_NAME = '''concat(
        JSONExtractString(p.payload, 'profile', 'name'),
        if(match(JSONExtractString(b.payload, 'operationalInfo', 'notes'), '^\\\\w+ building \\\\('),
           concat(' ', lower(extract(JSONExtractString(b.payload, 'operationalInfo', 'notes'), '^(\\\\w+ building)'))),
           ''))'''

_PLACE_COLUMNS = f'''
    b.id AS building_id,
    {_BUILDING_NAME} AS building,
    JSONExtractString(c.payload, 'city') AS city'''

LOW_LOCK_BATTERY_SQL = f'''
WITH
    toDate(parseDateTimeBestEffort({{snapshot_at:String}}), 'Europe/Berlin') AS today,
    unit_locks AS (
        SELECT u.id AS unit_id,
               JSONExtractString(step, 'lock', 'smartLockResourceId') AS lock_id,
               JSONExtractString(step, 'additionalInfo') AS step_note
        FROM units AS u
        ARRAY JOIN JSONExtractArrayRaw(u.payload, 'accessInfo', 'checkInSteps') AS step
        WHERE lock_id != ''
    ),
    upcoming AS (
        SELECT id, unit_id,
               toDate(JSONExtractString(payload, 'arrivalDate')) AS arrival,
               toDate(JSONExtractString(payload, 'departureDate')) AS departure,
               JSONExtractString(payload, 'guest', 'fullName') AS guest,
               JSONExtractString(payload, 'guest', 'trip', 'estimatedArrivalTime') AS eta
        FROM reservations
        WHERE JSONExtractString(payload, 'lifecycleState') NOT IN ('cancelled', 'expired', 'no_show')
    )
SELECT
    u.id AS unit_id,
    JSONExtractString(u.payload, 'profile', 'name') AS unit_name,
    {_PLACE_COLUMNS},
    JSONExtractString(lock.payload, 'name') AS lock_name,
    JSONExtract(lock.payload, 'batteryLevel', 'Nullable(Int64)') AS battery,
    JSONExtractString(lock.payload, 'status') AS lock_status,
    JSONExtractString(lock.payload, 'lastSeenAt') AS last_seen,
    any(ul.step_note) AS step_note,
    arraySort(x -> x.3, groupArray((r.id, r.guest, r.arrival, r.departure, r.eta))) AS stays
FROM unit_locks AS ul
JOIN smart_lock_devices AS lock ON lock.id = ul.lock_id
JOIN units AS u ON u.id = ul.unit_id
{_PLACE}
JOIN upcoming AS r ON r.unit_id = ul.unit_id
WHERE (battery < {{min_battery:UInt8}} OR lock_status != 'online')
  AND r.departure >= today
  AND r.arrival <= today + {{days_ahead:UInt8}}
GROUP BY unit_id, unit_name, building_id, building, city, lock_name, battery, lock_status, last_seen
ORDER BY battery
'''

DOUBLE_BOOKING_SQL = f'''
WITH
    toDate(parseDateTimeBestEffort({{snapshot_at:String}}), 'Europe/Berlin') AS today,
    active AS (
        SELECT id, unit_id,
               toDate(JSONExtractString(payload, 'arrivalDate')) AS arrival,
               toDate(JSONExtractString(payload, 'departureDate')) AS departure,
               JSONExtractString(payload, 'guest', 'fullName') AS guest,
               JSONExtractString(payload, 'channelName') AS channel,
               JSONExtractString(payload, 'paymentState') AS payment,
               parseDateTimeBestEffort(JSONExtractString(payload, 'reservationCreatedAt'), 'Europe/Berlin') AS created_at
        FROM reservations
        WHERE JSONExtractString(payload, 'lifecycleState') NOT IN ('cancelled', 'expired', 'no_show')
    )
SELECT
    u.id AS unit_id,
    JSONExtractString(u.payload, 'profile', 'name') AS unit_name,
    {_PLACE_COLUMNS},
    a.id AS first_id, a.guest AS first_guest, a.channel AS first_channel, a.payment AS first_payment,
    a.arrival AS first_arrival, a.departure AS first_departure, a.created_at AS first_created,
    x.id AS second_id, x.guest AS second_guest, x.channel AS second_channel, x.payment AS second_payment,
    x.arrival AS second_arrival, x.departure AS second_departure, x.created_at AS second_created,
    greatest(a.arrival, x.arrival) AS overlap_from,
    least(a.departure, x.departure) AS overlap_until
FROM active AS a
JOIN active AS x ON x.unit_id = a.unit_id
JOIN units AS u ON u.id = a.unit_id
{_PLACE}
WHERE a.created_at < x.created_at  -- each pair once, the earlier booking first
  AND a.arrival < x.departure AND x.arrival < a.departure
  AND least(a.departure, x.departure) > today
ORDER BY overlap_from
'''

# The departing guest asking in chat to stay longer, e.g. "bis 12:30 auschecken",
# "bis 13 Uhr bleiben" or "until 12:30"; no late check-out field exists in the data.
# Backslashes doubled: ClickHouse unescapes string literals before RE2 sees them.
_LATE_CHECKOUT_PATTERN = r'(?i)\\b(?:bis|until|till)\\s+(\\d{1,2}(?::\\d{2})?)'

TURNAROUND_CLASH_SQL = f'''
WITH
    toDate(parseDateTimeBestEffort({{snapshot_at:String}}), 'Europe/Berlin') AS today,
    active AS (
        SELECT id, unit_id,
               toDate(JSONExtractString(payload, 'arrivalDate')) AS arrival,
               toDate(JSONExtractString(payload, 'departureDate')) AS departure,
               JSONExtractString(payload, 'checkInTime') AS check_in_time,
               JSONExtractString(payload, 'checkOutTime') AS check_out_time,
               JSONExtractString(payload, 'guest', 'fullName') AS guest,
               JSONExtractString(payload, 'guest', 'trip', 'estimatedArrivalTime') AS eta
        FROM reservations
        WHERE JSONExtractString(payload, 'lifecycleState') NOT IN ('cancelled', 'expired', 'no_show')
    ),
    messages AS (
        SELECT reservation_id,
               parseDateTimeBestEffort(JSONExtractString(m, 'date')) AS sent_at,
               JSONExtractBool(m, 'isIncoming') AS from_guest,
               JSONExtractBool(m, 'isAutomation') AS automatic,
               JSONExtractString(m, 'sentBy') AS sent_by,
               extract(JSONExtractString(m, 'body'), '{_LATE_CHECKOUT_PATTERN}') AS asked_time
        FROM conversations
        ARRAY JOIN JSONExtractArrayRaw(payload, 'messages') AS m
    ),
    late_checkout AS (
        SELECT reservation_id,
               leftPad(argMaxIf(if(position(asked_time, ':') = 0, concat(asked_time, ':00'), asked_time),
                                sent_at, from_guest AND asked_time != ''), 5, '0') AS asked_until,
               maxIf(sent_at, from_guest AND asked_time != '') AS asked_at,
               argMaxIf(sent_by, sent_at, NOT from_guest AND NOT automatic) AS colleague,
               maxIf(sent_at, NOT from_guest AND NOT automatic) AS colleague_at
        FROM messages
        GROUP BY reservation_id
        HAVING countIf(from_guest AND asked_time != '') > 0
    ),
    departure_cleans AS (
        SELECT reservation_id,
               argMin(id, scheduled_at) AS job_id,
               min(scheduled_at) AS start,
               argMin(job_status, scheduled_at) AS status,
               argMin(assignees, scheduled_at) AS cleaner
        FROM (
            SELECT reservation_id, id,
                   toDateTime(concat(JSONExtractString(payload, 'scheduledDate'), ' ',
                                     JSONExtractString(payload, 'scheduledTime'), ':00'), 'Europe/Berlin') AS scheduled_at,
                   JSONExtractString(payload, 'status') AS job_status,
                   arrayStringConcat(JSONExtract(payload, 'assignees', 'Array(String)'), ', ') AS assignees
            FROM cleaning_and_repairs
            WHERE JSONExtractString(payload, 'name') LIKE 'Departure clean%'
        )
        GROUP BY reservation_id
    ),
    turnovers AS (
        SELECT
            o.unit_id AS unit_id, o.departure AS day,
            o.id AS out_id, o.guest AS out_guest, o.check_out_time AS booked_out,
            i.id AS in_id, i.guest AS in_guest, i.check_in_time AS check_in, i.eta AS in_eta,
            -- an older "until" in the chat belongs to another topic; only a recent ask past the booked time counts
            if(l.asked_at >= toDateTime(o.departure - 1, 'Europe/Berlin') AND l.asked_until > o.check_out_time,
               l.asked_until, '') AS late_until,
            if(late_until != '' AND l.colleague_at > l.asked_at, l.colleague, '') AS late_answered_by,
            toDateTime(concat(toString(o.departure), ' ', if(late_until != '', late_until, o.check_out_time), ':00'),
                       'Europe/Berlin') AS guest_leaves,
            toDateTime(concat(toString(o.departure), ' ', i.check_in_time, ':00'), 'Europe/Berlin') AS guest_arrives,
            c.job_id AS job_id, c.status AS job_status, c.cleaner AS cleaner,
            if(c.job_id = '', NULL, c.start) AS clean_start,
            -- only one unit states its cleaning time ("Cleaning takes 3h here"); the rest get the default
            ifNull(toUInt8OrNull(extract(JSONExtractString(u.payload, 'operationalInfo', 'notes'),
                                         '(?i)cleaning takes (\\\\d+) ?h')), 0) AS noted_clean_hours,
            if(noted_clean_hours > 0, noted_clean_hours, {{default_clean_hours:UInt8}}) AS clean_hours,
            greatest(clean_start, guest_leaves) + toIntervalHour(clean_hours) AS ready_at
        FROM active AS o
        JOIN active AS i ON i.unit_id = o.unit_id AND i.arrival = o.departure
        JOIN units AS u ON u.id = o.unit_id
        LEFT JOIN departure_cleans AS c ON c.reservation_id = o.id
        LEFT JOIN late_checkout AS l ON l.reservation_id = o.id
        WHERE o.departure BETWEEN today AND today + {{days_ahead:UInt8}}
    )
SELECT
    t.* EXCEPT (unit_id),
    t.unit_id AS unit_id,
    JSONExtractString(u.payload, 'profile', 'name') AS unit_name,
    {_PLACE_COLUMNS},
    clean_start IS NULL AS no_cleaning,
    clean_start < guest_leaves AS cleaner_before_guest_leaves,
    ready_at > guest_arrives AS not_ready_for_check_in
FROM turnovers AS t
JOIN units AS u ON u.id = t.unit_id
{_PLACE}
WHERE no_cleaning OR cleaner_before_guest_leaves OR not_ready_for_check_in
ORDER BY day, unit_name
'''

BUILDING_INCIDENT_SQL = f'''
WITH open_cases AS (
    SELECT pair.1 AS case_id, pair.2 AS unit_id
    FROM (SELECT arrayJoin(arrayZip({{case_ids:Array(String)}}, {{unit_ids:Array(String)}})) AS pair)
)
SELECT
    {_PLACE_COLUMNS},
    arraySort(groupUniqArray(JSONExtractString(u.payload, 'profile', 'name'))) AS unit_names,
    arraySort(groupUniqArray(u.id)) AS unit_ids,
    arraySort(groupArray(oc.case_id)) AS case_ids
FROM open_cases AS oc
JOIN units AS u ON u.id = oc.unit_id
{_PLACE}
GROUP BY building_id, building, city
-- two cases on one flat are that flat's problem; two flats is the building's
HAVING length(unit_ids) >= 2
ORDER BY length(case_ids) DESC, building
'''


def _finding(detector, key_part, scope, row, urgency, title, summary, facts,
             reservation_ids=(), related_case_ids=()):
    return {
        'detector': detector,
        'rule_id': f'detector.{detector}',
        'key': f'{detector}:{key_part}',
        'scope': scope,
        'unit_id': row.get('unit_id'),
        'unit_name': row.get('unit_name'),
        'building': row['building'],
        'building_id': row['building_id'],
        'city': row['city'],
        'reservation_ids': list(reservation_ids),
        'urgency': urgency,
        'title': title,
        'summary': summary,
        'facts': [[label, str(value)] for label, value in facts],
        'related_case_ids': list(related_case_ids),
    }


def _day(value):
    return value.strftime('%a %d.%m')


def _time(value):
    return value.strftime('%H:%M')


def _rows(client, sql, parameters):
    return list(client.query(sql, parameters=parameters).named_results())


def low_lock_battery_findings(rows, today):
    findings = []
    for row in rows:
        stays = row['stays']
        _, first_guest, first_arrival, _, first_eta = stays[0]
        level = 'offline' if row['lock_status'] != 'online' else f"{row['battery']}%"
        urgency = 'Urgent' if first_arrival <= today else 'High'
        when = ('staying now' if first_arrival < today else
                'arriving today' if first_arrival == today else f'arriving {_day(first_arrival)}')
        facts = [
            ['Lock', row['lock_name']],
            ['Battery', '-' if row['battery'] is None else f"{row['battery']}%"],
            ['Status', row['lock_status']],
            ['Last seen', row['last_seen']],
        ]
        if row['step_note']:
            facts.append(['Door note', row['step_note']])
        for _, guest, arrival, departure, eta in stays:
            facts.append(['Guest', f"{guest}, {_day(arrival)} to {_day(departure)}"
                                   + (f', ETA {eta}' if eta else '')])
        findings.append(_finding(
            'low_lock_battery', row['unit_id'], 'unit', row, urgency,
            f"{row['unit_name']}: door lock {level}",
            f"The {row['lock_name']} lock is {'offline' if level == 'offline' else 'at ' + level + ' battery'} "
            f"and {first_guest} depends on it, {when}"
            + (f' (ETA {first_eta})' if first_eta and first_arrival >= today else '')
            + '. Change the batteries before the guest reaches the door.',
            facts, reservation_ids=[s[0] for s in stays]))
    return findings


def double_booking_findings(rows, today):
    findings = []
    for row in rows:
        days_until = (row['overlap_from'] - today).days
        urgency = 'Urgent' if days_until <= 1 else 'High' if days_until <= 7 else 'Medium'
        nights = (row['overlap_until'] - row['overlap_from']).days
        first = (row['first_guest'], row['first_channel'], row['first_arrival'], row['first_departure'],
                 row['first_payment'], row['first_created'])
        second = (row['second_guest'], row['second_channel'], row['second_arrival'], row['second_departure'],
                  row['second_payment'], row['second_created'])
        facts = [
            [f'Booking {n}', f'{guest} via {channel}, {_day(arrival)} to {_day(departure)}, {payment}, '
                             f'booked {created:%d.%m. %H:%M}']
            for n, (guest, channel, arrival, departure, payment, created) in ((1, first), (2, second))
        ]
        facts.append(['Overlap', f"{nights} night{'s' if nights != 1 else ''}, "
                                 f"{_day(row['overlap_from'])} to {_day(row['overlap_until'])}"])
        findings.append(_finding(
            'double_booking', f"{row['unit_id']}:{row['first_id']}:{row['second_id']}", 'unit', row, urgency,
            f"{row['unit_name']} double booked from {_day(row['overlap_from'])}",
            f"{row['second_guest']} ({row['second_channel']}) was booked on top of {row['first_guest']} "
            f"({row['first_channel']}) for {nights} night{'s' if nights != 1 else ''} from "
            f"{_day(row['overlap_from'])}. One of them needs another flat.",
            facts, reservation_ids=[row['first_id'], row['second_id']]))
    return findings


def turnaround_clash_findings(rows, today):
    findings = []
    for row in rows:
        problems = []
        if row['no_cleaning']:
            problems.append('there is no departure cleaning planned')
        if row['cleaner_before_guest_leaves']:
            problems.append(f"the cleaning starts {_time(row['clean_start'])}, before "
                            f"{row['out_guest']} leaves at {_time(row['guest_leaves'])}"
                            + (' (late check-out asked in chat)' if row['late_until'] else ''))
        if row['not_ready_for_check_in'] and not row['no_cleaning']:
            problems.append(f"the flat is ready {_time(row['ready_at'])} at the earliest, after the "
                            f"{row['check_in']} check-in")
        days_until = (row['day'] - today).days
        urgency = 'Urgent' if days_until == 0 else 'High' if days_until == 1 else 'Medium'
        out_time = row['booked_out'] + (f", asked for {row['late_until']}" if row['late_until'] else '')
        if row['late_answered_by']:
            out_time += f" (answered by {row['late_answered_by']})"
        facts = [
            ['Check-out', f"{row['out_guest']}, {out_time}"],
            ['Cleaning', 'none planned' if row['no_cleaning'] else
             f"job {row['job_id']} at {_time(row['clean_start'])} ({row['cleaner']}, {row['job_status']})"],
            ['Cleaning time', f"{row['clean_hours']} h" + ('' if row['noted_clean_hours'] else ' (assumed)')],
            ['Check-in', f"{row['in_guest']}, {row['check_in']}" + (f", ETA {row['in_eta']}" if row['in_eta'] else '')],
        ]
        if not row['no_cleaning']:
            facts.append(['Ready by', _time(row['ready_at'])])
        findings.append(_finding(
            'turnaround_clash', f"{row['unit_id']}:{row['day']}", 'unit', row, urgency,
            f"{row['unit_name']}: turnaround clash {_day(row['day'])}",
            f"{row['unit_name']} turns over {_day(row['day'])}, but " + ' and '.join(problems) + '.',
            facts, reservation_ids=[row['out_id'], row['in_id']]))
    return findings


def building_incident_findings(rows):
    findings = []
    for row in rows:
        units = len(row['unit_ids'])
        findings.append(_finding(
            'building_incident', row['building_id'], 'building', {**row, 'unit_id': None, 'unit_name': None},
            'Urgent' if units >= 3 else 'High',
            f"{row['building']}: {len(row['case_ids'])} open cases in {units} flats",
            f"{', '.join(row['unit_names'])} all have open cases. It may be one building-wide cause "
            '(heating, water, door or network) rather than separate flat problems.',
            [['Flats', ', '.join(row['unit_names'])], ['Open cases', ', '.join(row['case_ids'])]],
            related_case_ids=row['case_ids']))
    return findings


def run_detectors(client, snapshot_at, open_cases=(), staff_client=None,
                  min_battery=15, days_ahead=3, default_clean_hours=2):
    """client reads the guest-facing tables; staff_client (default: client) must also
    read cleaning_and_repairs and conversations, which the reader user cannot."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    today = datetime.fromisoformat(snapshot_at).astimezone(ZoneInfo('Europe/Berlin')).date()
    window = {'snapshot_at': snapshot_at, 'days_ahead': days_ahead}
    findings = []
    findings += low_lock_battery_findings(_rows(client, LOW_LOCK_BATTERY_SQL, {**window, 'min_battery': min_battery}),
                                          today)
    findings += double_booking_findings(_rows(client, DOUBLE_BOOKING_SQL, window), today)
    findings += turnaround_clash_findings(_rows(staff_client or client, TURNAROUND_CLASH_SQL,
                                                {**window, 'default_clean_hours': default_clean_hours}), today)
    open_cases = list(open_cases)
    if open_cases:
        findings += building_incident_findings(_rows(client, BUILDING_INCIDENT_SQL, {
            'case_ids': [str(c['case_id']) for c in open_cases],
            'unit_ids': [str(c['unit_id']) for c in open_cases],
        }))
    return findings


def _print_table(findings):
    print(f"{'URGENCY':<8} {'DETECTOR':<18} {'WHERE':<32} TITLE")
    for f in findings:
        where = f['unit_name'] or f['building']
        print(f"{f['urgency']:<8} {f['detector']:<18} {where[:32]:<32} {f['title']}")
        print(f"{'':<8} key {f['key']}")
        for label, value in f['facts']:
            print(f"{'':<8}   {label}: {value}")
        print(f"{'':<8}   -> {f['summary']}")
        print()


def main():
    from config import CASE_DB, DATA, db
    parser = argparse.ArgumentParser(description='Run the ClickHouse detectors on the snapshot.')
    parser.add_argument('--case', action='append', default=[], metavar='CASE_ID=UNIT_ID',
                        help='an open case for the building detector; default: active cases in the case store')
    parser.add_argument('--json', action='store_true', help='print findings as JSON')
    args = parser.parse_args()
    snapshot_at = json.loads((DATA / '_meta.json').read_text())['snapshotAt']
    if args.case:
        open_cases = [dict(zip(('case_id', 'unit_id'), c.split('=', 1))) for c in args.case]
    elif CASE_DB.exists():
        from case_store import CaseStore
        open_cases = CaseStore(CASE_DB).active_cases()
    else:
        open_cases = []
    findings = run_detectors(db(), snapshot_at, open_cases, staff_client=db(False))
    if args.json:
        print(json.dumps(findings, indent=2, ensure_ascii=False))
    else:
        print(f'Snapshot {snapshot_at}, {len(open_cases)} open cases, {len(findings)} findings\n')
        _print_table(findings)


if __name__ == '__main__':
    main()
