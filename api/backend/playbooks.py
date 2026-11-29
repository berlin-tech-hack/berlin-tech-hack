"""Reviewed, deterministic support playbooks exposed to the voice agent."""


WIFI_PLAYBOOK = {
    'id': 'wifi_connectivity_v1',
    'issue_type': 'wifi',
    'version': 1,
    'title': 'Wi-Fi connectivity',
    'goal': 'Restore the verified guest’s connection without exposing other stays’ credentials or opening equipment.',
    'steps': (
        {
            'id': 'confirm_scope',
            'instruction': 'Ask whether the problem affects one device or every device in the apartment.',
            'allowed_outcomes': ('one_device', 'all_devices', 'unknown'),
        },
        {
            'id': 'confirm_ssid',
            'instruction': 'Ask the guest to open Wi-Fi settings and confirm the selected network is “{ssid}”. If they need the password, give only the one get_wifi_credentials returns for this verified stay; never ask them to read a password aloud. If they switch to the right network, ask whether a webpage now loads: record switched_to_correct_ssid only if it does, otherwise cannot_connect.',
            'allowed_outcomes': ('correct_ssid', 'switched_to_correct_ssid', 'cannot_connect', 'ssid_unavailable'),
            'terminal_actions': {'switched_to_correct_ssid': 'resolve'},
        },
        {
            'id': 'power_cycle_router',
            'instruction': 'If it is safely reachable at {router_location}, ask the guest to unplug only the router power cable, wait 30 seconds, reconnect it, and allow five minutes. Never advise opening equipment or touching damaged cables.',
            'allowed_outcomes': ('completed', 'unsafe_or_unreachable', 'declined'),
            'terminal_actions': {'unsafe_or_unreachable': 'escalate', 'declined': 'escalate'},
        },
        {
            'id': 'retest_connection',
            'instruction': 'Ask the guest to reconnect to Wi-Fi and test a normal webpage. Ask explicitly whether the connection now works.',
            'allowed_outcomes': ('resolved', 'unresolved'),
            'terminal_actions': {'resolved': 'resolve', 'unresolved': 'escalate'},
        },
    ),
    'escalation': {'team': 'maintenance', 'priority': 'normal'},
}


HEATING_PLAYBOOK = {
    'id': 'heating_hot_water_v1',
    'issue_type': 'heating',
    'version': 1,
    'title': 'Heating or hot water',
    'goal': 'Restore normal controls when safe and identify hazards without asking a guest to repair heating equipment.',
    'steps': (
        {
            'id': 'heating_safety_check',
            'instruction': 'First ask whether there is a gas smell, carbon-monoxide alarm, smoke or sparks, or an active water leak. Do not continue normal troubleshooting if any is present.',
            'allowed_outcomes': ('no_hazard', 'gas_or_co_alarm', 'smoke_or_sparks', 'active_water_leak'),
            'terminal_actions': {
                'gas_or_co_alarm': 'emergency',
                'smoke_or_sparks': 'emergency',
                'active_water_leak': 'emergency',
            },
            'guest_instructions': {
                'gas_or_co_alarm': 'Tell the guest to leave the apartment if safe, avoid flames and electrical switches, and call local emergency services from outside. Do not claim Arbio called them.',
                'smoke_or_sparks': 'Tell the guest to move away, leave if safe, avoid touching equipment, and call local emergency services. Do not claim Arbio called them.',
                'active_water_leak': 'Tell the guest to keep away from wet electrical equipment, leave the affected area if needed, and call local emergency services if there is immediate danger.',
            },
        },
        {
            'id': 'heating_confirm_scope',
            'instruction': 'Ask whether heating, hot water, or both are unavailable and whether the whole apartment is affected.',
            'allowed_outcomes': ('heating_only', 'hot_water_only', 'both', 'unknown'),
        },
        {
            'id': 'heating_check_controls',
            'instruction': 'Ask the guest to check only normal user controls: confirm the thermostat is on and set above room temperature. They must not open the boiler, remove panels, bleed radiators, or perform gas or electrical work.',
            'allowed_outcomes': ('thermostat_adjusted', 'controls_already_on', 'controls_unavailable', 'error_displayed'),
            # An error code needs a technician; waiting ten minutes on the phone will not clear it.
            'terminal_actions': {'error_displayed': 'escalate'},
        },
        {
            'id': 'heating_retest',
            'instruction': 'After a normal control adjustment, allow up to ten minutes and ask whether heating or hot water has returned. If no adjustment was possible, ask whether the problem remains.',
            'allowed_outcomes': ('resolved', 'unresolved'),
            'terminal_actions': {'resolved': 'resolve', 'unresolved': 'escalate'},
        },
    ),
    'escalation': {'team': 'maintenance', 'priority': 'high'},
    'routing_overrides': {
        'gas_or_co_alarm': {'priority': 'urgent'},
        'smoke_or_sparks': {'priority': 'urgent'},
        'active_water_leak': {'priority': 'urgent'},
    },
}


ACCESS_PLAYBOOK = {
    'id': 'access_smart_lock_v2',
    'issue_type': 'access',
    'version': 2,
    'title': 'Apartment access or smart lock',
    'goal': 'Restore access using reservation-scoped instructions and a reviewed backup when available, without damaging a lock.',
    'steps': (
        {
            'id': 'access_safety_check',
            'instruction': 'Ask whether the guest is safely outside or inside. If anyone is trapped, threatened, or unable to leave during an emergency, stop normal troubleshooting.',
            'allowed_outcomes': ('safe', 'unsafe_or_trapped'),
            'terminal_actions': {'unsafe_or_trapped': 'emergency'},
            'guest_instructions': {
                'unsafe_or_trapped': 'Tell the guest to call local emergency services immediately if they cannot leave during danger or are being threatened. Do not ask them to force or dismantle the lock.',
            },
        },
        {
            'id': 'access_identify_problem',
            'instruction': 'Ask whether they are at the correct entrance and whether the problem is a missing instruction or code, missing key, unresponsive keypad, or an inside lock problem. Never ask them to say an access code aloud.',
            'allowed_outcomes': ('locked_outside', 'code_or_instructions_missing', 'key_missing', 'keypad_unresponsive', 'inside_lock_issue', 'unknown'),
        },
        {
            'id': 'access_safe_retry',
            'instruction': 'Call get_guest_access_instructions if the verified guest is missing their primary instructions. If a keypad is unresponsive, call get_lock_status and clearly state its snapshot time. Help them verify the entrance, wake the keypad once, and retry the documented action once. Never force or dismantle a lock.',
            'allowed_outcomes': ('corrected_entrance', 'retry_completed', 'no_code_available', 'lock_unresponsive', 'visible_damage'),
            'terminal_actions': {
                'visible_damage': 'escalate',
            },
        },
        {
            'id': 'access_retest',
            'instruction': 'Ask whether the primary instructions or safe retry let the guest enter or safely operate the door.',
            'allowed_outcomes': ('resolved', 'unresolved'),
            'terminal_actions': {'resolved': 'resolve'},
        },
        {
            'id': 'access_backup',
            'instruction': 'Call get_backup_key with this case ID. If it returns an available reviewed backup, read the exact location and code to the verified guest. If unavailable, do not invent a code.',
            'allowed_outcomes': ('backup_provided', 'backup_unavailable'),
            'terminal_actions': {'backup_unavailable': 'escalate'},
        },
        {
            'id': 'access_backup_retest',
            'instruction': 'Ask whether the guest found the backup key and can now enter. Do not ask them to say the code aloud.',
            'allowed_outcomes': ('resolved', 'unresolved'),
            'terminal_actions': {'resolved': 'resolve', 'unresolved': 'escalate'},
        },
    ),
    'escalation': {'team': 'local_operations', 'priority': 'urgent'},
}


CLEANING_PLAYBOOK = {
    'id': 'cleaning_complaint_v1',
    'issue_type': 'cleaning',
    'version': 1,
    'title': 'Cleaning complaint',
    'goal': 'Understand the affected area and guest impact without pressuring the guest to clean the apartment themselves.',
    'steps': (
        {
            'id': 'cleaning_identify_problem',
            'instruction': 'Ask which area is affected and whether the problem is a missed clean, bedding or towels, bathroom or kitchen cleanliness, pests or biological waste, or something else.',
            'allowed_outcomes': ('missed_clean', 'bedding_or_towels', 'bathroom_or_kitchen', 'pests_or_biohazard', 'other'),
        },
        {
            'id': 'cleaning_assess_impact',
            'instruction': 'Ask whether the apartment is still usable, one room is unusable, or the whole apartment is unusable. Do not require photographs before offering help.',
            'allowed_outcomes': ('minor_but_usable', 'room_unusable', 'whole_unit_unusable'),
        },
        {
            'id': 'cleaning_choose_resolution',
            'instruction': 'Ask what would help now: a re-clean, replacement supplies such as bedding or towels, relocation review because the unit is unusable, or whether the issue is already resolved.',
            'allowed_outcomes': ('resolved', 'needs_reclean', 'needs_supplies', 'needs_relocation_review'),
            'terminal_actions': {
                'resolved': 'resolve',
                'needs_reclean': 'escalate',
                'needs_supplies': 'escalate',
                'needs_relocation_review': 'escalate',
            },
        },
    ),
    'escalation': {'team': 'cleaning', 'priority': 'normal'},
    'routing_overrides': {
        # The board's rules treat pests as Urgent and block the flat; the call ticket must not say less.
        'pests_or_biohazard': {'priority': 'urgent'},
        'room_unusable': {'priority': 'high'},
        'whole_unit_unusable': {'team': 'guest_experience', 'priority': 'urgent'},
        'needs_relocation_review': {'team': 'guest_experience', 'priority': 'urgent'},
    },
}


ITEM_PLAYBOOK = {
    'id': 'missing_broken_item_v1',
    'issue_type': 'broken_item',
    'version': 1,
    'title': 'Missing or broken apartment item',
    'goal': 'Resolve a safe appliance retry when possible and route missing or unsafe items to the correct team.',
    'steps': (
        {
            'id': 'item_classify',
            'instruction': 'Ask which item is missing or broken and classify it as bedding or an amenity, an appliance or fixture, furniture, plumbing, an access item such as a key, or unknown.',
            'allowed_outcomes': ('bedding_or_amenity', 'appliance_or_fixture', 'furniture', 'plumbing', 'access_item', 'unknown'),
        },
        {
            'id': 'item_safety_check',
            'instruction': 'Ask whether there are sharp edges or broken glass, electrical damage or a burning smell, or an active water leak. Do not ask the guest to touch or test an unsafe item.',
            'allowed_outcomes': ('safe_and_intact', 'sharp_or_broken_glass', 'electrical_damage_or_smell', 'active_water_leak'),
            'terminal_actions': {
                'sharp_or_broken_glass': 'emergency',
                'electrical_damage_or_smell': 'emergency',
                'active_water_leak': 'emergency',
            },
            'guest_instructions': {
                'sharp_or_broken_glass': 'Tell the guest to keep people and pets away and not handle the broken material.',
                'electrical_damage_or_smell': 'Tell the guest to move away, avoid touching or switching the item, and call local emergency services if there is smoke or immediate danger.',
                'active_water_leak': 'Tell the guest to avoid wet electrical equipment and leave the affected area if there is immediate danger.',
            },
        },
        {
            'id': 'item_safe_retry',
            'instruction': 'Only for a dry, visibly undamaged plug-in appliance, ask the guest to switch it off and on once using normal controls. For missing items, furniture, plumbing, access items, or anything uncertain, record not applicable and do not ask for a repair.',
            'allowed_outcomes': ('resolved', 'unresolved', 'not_applicable', 'became_unsafe'),
            'terminal_actions': {
                'resolved': 'resolve',
                'unresolved': 'escalate',
                'not_applicable': 'escalate',
                'became_unsafe': 'emergency',
            },
            'guest_instructions': {
                'became_unsafe': 'Tell the guest to stop using the item, move away, and call local emergency services if there is smoke, fire, flooding, or immediate danger.',
            },
        },
    ),
    'escalation': {'team': 'maintenance', 'priority': 'normal'},
    'routing_overrides': {
        'bedding_or_amenity': {'team': 'cleaning'},
        'access_item': {'team': 'local_operations', 'priority': 'high'},
        'plumbing': {'team': 'maintenance', 'priority': 'high'},
        'sharp_or_broken_glass': {'team': 'maintenance', 'priority': 'urgent'},
        'electrical_damage_or_smell': {'team': 'maintenance', 'priority': 'urgent'},
        'active_water_leak': {'team': 'maintenance', 'priority': 'urgent'},
        'became_unsafe': {'team': 'maintenance', 'priority': 'urgent'},
    },
}


NOISE_PLAYBOOK = {
    'id': 'noise_complaint_v1',
    'issue_type': 'noise',
    'version': 1,
    'title': 'Noise complaint',
    'goal': 'Check immediate safety and route an ongoing disturbance without asking the guest to confront anyone.',
    'steps': (
        {
            'id': 'noise_safety_check',
            'instruction': 'Ask whether there are threats, violence, forced entry, or a medical emergency. Never ask the guest to confront the source of noise.',
            'allowed_outcomes': ('no_immediate_danger', 'threats_or_violence', 'medical_emergency'),
            'terminal_actions': {'threats_or_violence': 'emergency', 'medical_emergency': 'emergency'},
            'guest_instructions': {
                'threats_or_violence': 'Tell the guest to move to a safe place and call local emergency services. Do not ask them to confront anyone and do not claim Arbio called police.',
                'medical_emergency': 'Tell the guest to call local emergency services and follow their instructions. Do not claim Arbio called them.',
            },
        },
        {
            'id': 'noise_identify_source',
            'instruction': 'Ask whether the noise appears to come from another apartment, a shared building area, the street, construction, or an unknown source. Do not request another guest’s identity.',
            'allowed_outcomes': ('another_apartment', 'shared_area', 'street', 'construction', 'unknown'),
        },
        {
            'id': 'noise_current_status',
            'instruction': 'Use reviewed quiet-hours guidance only if retrieved. Ask whether the noise has stopped, is intermittent, or is still ongoing. Do not invent quiet hours or advise confrontation.',
            'allowed_outcomes': ('resolved', 'intermittent', 'ongoing'),
            'terminal_actions': {'resolved': 'resolve', 'intermittent': 'escalate', 'ongoing': 'escalate'},
        },
    ),
    'escalation': {'team': 'local_operations', 'priority': 'high'},
    'routing_overrides': {
        'threats_or_violence': {'priority': 'urgent'},
        'medical_emergency': {'priority': 'urgent'},
    },
}


PLAYBOOKS = {
    book['issue_type']: book
    for book in (WIFI_PLAYBOOK, HEATING_PLAYBOOK, ACCESS_PLAYBOOK, CLEANING_PLAYBOOK, ITEM_PLAYBOOK, NOISE_PLAYBOOK)
}

ALIASES = {
    'wifi': 'wifi', 'wlan': 'wifi', 'internet': 'wifi', 'wificonnectivity': 'wifi',
    'heating': 'heating', 'hotwater': 'heating', 'noheat': 'heating', 'boiler': 'heating',
    'access': 'access', 'lock': 'access', 'lockout': 'access', 'smartlock': 'access', 'door': 'access',
    'cleaning': 'cleaning', 'cleanliness': 'cleaning', 'dirtyapartment': 'cleaning',
    'missingitem': 'broken_item', 'brokenitem': 'broken_item', 'brokenappliance': 'broken_item', 'appliance': 'broken_item',
    'noise': 'noise', 'noisecomplaint': 'noise', 'loudneighbor': 'noise',
}


def playbook(issue_type):
    """Return an allowlisted playbook, accepting voice-friendly aliases."""
    key = str(issue_type or '').strip().casefold().replace('-', '').replace('_', '').replace(' ', '')
    return PLAYBOOKS.get(ALIASES.get(key))


def outcome_policy(book, step_id, outcome):
    """Return the reviewed action and guest instruction for one recorded outcome."""
    for step in book['steps']:
        if step['id'] == step_id:
            return {
                'action': step.get('terminal_actions', {}).get(outcome),
                'guest_instruction': step.get('guest_instructions', {}).get(outcome),
            }
    return {'action': None, 'guest_instruction': None}


def escalation_policy(book, events):
    """Apply reviewed team/priority overrides from all recorded playbook outcomes."""
    policy = dict(book['escalation'])
    overrides = book.get('routing_overrides', {})
    order = ('low', 'normal', 'high', 'urgent')
    for event in events:
        if event.get('event_type') == 'playbook_step':
            override = dict(overrides.get(event.get('payload', {}).get('outcome'), {}))
            # A later, milder outcome (a room unusable) must not undo an earlier urgent one (pests).
            if order.index(override.get('priority', 'low')) < order.index(policy['priority']):
                override.pop('priority', None)
            policy.update(override)
    return policy


def render_step(book, index, context):
    steps = book['steps']
    if index >= len(steps):
        return None
    step = steps[index]
    values = {
        'ssid': context.get('ssid') or 'the network name shown in the apartment profile',
        'router_location': context.get('router_location') or 'the recorded router location',
    }
    return {
        'index': index,
        'id': step['id'],
        'instruction': step['instruction'].format(**values),
        'allowed_outcomes': list(step['allowed_outcomes']),
    }


# --- Operating policy -------------------------------------------------------
# Plain data for the staff copilot and the rule engine. Everything here is
# quoted from Arbio's own material; where the material gives no number the
# field says so instead of guessing, so nobody quotes an invented limit.

HOW = 'HOW_WE_WORK.md'
PROPS = 'api/data/properties.json'

# One table for all playbooks: HOW_WE_WORK states a single response target per priority.
SLA_TARGETS = {
    'urgent': 'at once',
    'high': 'within 2 hours',
    'medium': 'the same working day',
    'low': 'within 24 hours',
}

# Property facts that drive per-owner rules. Keyed by resourceId; other ids resolve in _property().
PROPERTIES = {
    'prp-0efd576848a5': {
        'name': 'Lindenhof', 'id_reference': 'PRP-9010', 'pms_id': '7001.7101', 'city': 'Berlin',
        'owner_repair_limit_eur': 300,
        'owner_repair_source': f'{PROPS} prp-0efd576848a5 operationalInfo.notes: "Wants a call BEFORE any repair over 300 EUR. Smaller stuff just do and send invoice."',
    },
    'prp-2907a8a99479': {'name': 'Kanalblick', 'id_reference': 'PRP-9020', 'pms_id': '7001.7102', 'city': 'Berlin'},
    'prp-2a58d584daf5': {'name': 'Hofgarten Residenz', 'id_reference': 'PRP-9030', 'pms_id': '7002.7103', 'city': 'Wien'},
    'prp-6ba760f356ae': {
        'name': 'Stadtbahnbogen', 'id_reference': 'PRP-9040', 'pms_id': '7002.7104', 'city': 'Wien',
        'owner_notice_before_entry': True,
    },
}

# Scope "default" is what the problem normally affects; "wider" says what makes it bigger.
POLICY = {
    'wifi': {
        'scope': {'default': 'unit', 'wider': []},
        'teams': ['Guest Communication', 'Property Management', 'technician'],
        'process_documented': True,
        'sources': [f'{HOW} template 8'],
    },
    'heating': {
        'scope': {
            'default': 'unit',
            'wider': [
                {'to': 'building', 'when': 'the unit is on central heating or central hot water of the building (e.g. Lindenhof front building, run by HV Brandl; Hofgarten) and neighbours are affected',
                 'source': f'api/data/units.json technical.heating; {PROPS} bld-c4dd6b9eba2c; {HOW} template 11'},
            ],
        },
        'teams': ['Guest Communication', 'Property Management', 'technician', 'Guest Experience', 'building management (building-wide)'],
        'process_documented': True,
        'sources': [f'{HOW} templates 7 and 11'],
    },
    'access': {
        'scope': {
            'default': 'reservation',
            'wider': [
                {'to': 'unit', 'when': 'the lock or keypad itself is faulty, so the next guest is affected too', 'source': f'{HOW} template 6 (job stays open until the key is back)'},
                {'to': 'building', 'when': 'the house door or garage gate is the problem', 'source': f'{HOW} template 11; {PROPS} Kanalblick building notes'},
            ],
        },
        'teams': ['Guest Communication', 'Property Management', 'cleaning partner', 'Guest Experience', 'technician (locksmith)'],
        'process_documented': True,
        'sources': [f'{HOW} template 6'],
    },
    'cleaning': {
        'scope': {
            'default': 'reservation',
            'wider': [
                {'to': 'unit', 'when': 'the unit is unusable, so a move is needed and the empty flat is blocked', 'source': f'{HOW} templates 9 and 10'},
            ],
        },
        'teams': ['Guest Communication', 'cleaning partner', 'Guest Experience', 'Property Management'],
        'process_documented': True,
        'sources': [f'{HOW} template 9'],
    },
    'broken_item': {
        'scope': {
            'default': 'unit',
            'wider': [
                {'to': 'building', 'when': 'neighbours are affected or water comes from the ceiling, or it is the lift, house door, water or power', 'source': f'{HOW} template 11'},
            ],
        },
        'teams': ['Guest Communication', 'Property Management', 'technician', 'owner', 'cleaning partner'],
        'process_documented': True,
        'sources': [f'{HOW} template 7'],
    },
    'noise': {
        'scope': {
            'default': 'reservation',
            'wider': [
                {'to': 'building', 'when': 'the source is a shared area or neighbours complain repeatedly (Hofgarten: two complaints and the owner gets a letter)', 'source': f'{PROPS} prp-2a58d584daf5 operationalInfo.notes'},
            ],
        },
        # HOW_WE_WORK lists noise under "Not covered here"; teams below come from property notes.
        'teams': ['Guest Communication', 'Property Management'],
        'process_documented': False,
        'sources': [f'{HOW} "Not covered here"', f'{PROPS} prp-2a58d584daf5'],
    },
}

REPAIR_ISSUES = ('wifi', 'heating', 'access', 'broken_item')

PRECEDENTS = (
    {'decision': '15% of the stay refunded for mould', 'issue_types': ['cleaning', 'broken_item'], 'amount': '15%',
     'source': 'api/data/conversations.json eb53c29a-c778-4610-a5b8-d6fec4f1af17 (rsv-85d630daec9b)'},
    {'decision': 'one night refunded for slow wifi', 'issue_types': ['wifi'], 'amount': 'one night (97 EUR)',
     'source': 'api/data/conversations.json 4c726bfa-34c1-46d7-ad9c-886981bc891e (rsv-b4009559be7f); 97 EUR from arbio-bbh-2026/docs/tmp/observations.json'},
    {'decision': '20 EUR refunded for a dirty arrival', 'issue_types': ['cleaning'], 'amount': '20 EUR',
     'source': 'api/data/conversations.json 00209919-63b1-445d-acae-6cf252065e4e (rsv-35ac6d10e753)'},
    {'decision': 'cold night: Guest Communication left the gesture to Guest Experience; the guest later asked for 40% and no amount was decided', 'issue_types': ['heating'], 'amount': None,
     'source': 'api/data/conversations.json fea2743b-3344-4fac-a236-d5e7261a718a'},
)

GUARDRAILS = (
    'Never ask a guest to wait without saying until when.',
    'Technicians do not promise guests dates or money; only the case owner does.',
    'No answer from the guest is not a yes; do not treat silence as consent.',
    'Announce every visit during a stay; nobody enters if the guest says no.',
    'Fix first, compensate second; a refund alone does not close a case.',
    'Never repeat steps the guest already tried.',
    'Never reveal internal notes (owner remarks, codes, staff names or costs) to the guest.',
)


def _property(property_id):
    pid = str(property_id or '').strip()
    if not pid:
        return None
    for key, prop in PROPERTIES.items():
        # Units carry the property's pmsId as a prefix, so a unit's pmsId resolves too.
        if pid in (key, prop['id_reference'], prop['pms_id']) or pid.startswith(prop['pms_id'] + '.'):
            return {'resourceId': key, **prop}
    return None


def _approval_rules(issue_type, prop):
    rules = []
    if issue_type in REPAIR_ISSUES:
        limit = prop.get('owner_repair_limit_eur') if prop else None
        rules.append({
            'id': 'owner_approval_repair',
            'text': (f'Call the owner via Property Management before any repair over {limit} EUR; smaller repairs go ahead and are invoiced.'
                     if limit else
                     "Repairs above the agreed budget, or any change to the building or flat, need the owner's written consent via Property Management; owners talk only to Property Management."),
            'limit_eur': limit,
            'limit_source': prop['owner_repair_source'] if limit else 'no per-property limit in the data',
            'source': f'{HOW} "Rules that hold for most cases" and template 7 step 5',
        })
        if limit:
            rules.append({
                'id': 'owner_consent_written_general',
                'text': "Repairs above the agreed budget, or any change to the building or flat, need the owner's written consent via Property Management.",
                'limit_eur': None,
                'source': f'{HOW} "Rules that hold for most cases"',
            })
    if issue_type in ('heating', 'broken_item') and (not prop or prop['city'] == 'Berlin'):
        rules.append({
            'id': 'technician_weekend_surcharge',
            'text': 'Haustechnik Kowalczyk (Berlin heating and plumbing) charges 180 EUR call-out plus hours at the weekend; check it against the owner limit before approving a same-day visit.',
            'limit_eur': None,
            'cost_eur': 180,
            'source': 'api/data/people.json b70fe5232d0d2703da973a5d',
        })
    if issue_type == 'heating':
        rules.append({
            'id': 'building_emergency_spend_decision',
            'text': 'If a building emergency has no plan after 60 minutes, the Property Management lead decides about spending money or a move.',
            'limit_eur': None,
            'source': f'{HOW} template 11 step 5 (limits not set yet)',
        })
    if prop and prop.get('owner_notice_before_entry'):
        rules.append({
            'id': 'owner_notice_before_entry',
            'text': 'Tell the owner (Herr Lechner, same building) before anybody, such as a technician or pest control, enters the flat.',
            'limit_eur': None,
            'source': f'{PROPS} prp-6ba760f356ae operationalInfo.notes',
        })
    rules.append({
        'id': 'compensation_authority',
        'text': 'Guest Communication decides within set limits; above them Guest Experience approves; very large cases need senior people and Finance. A bad-review threat does not change the amount.',
        'limit_eur': None,
        'cap': 'not in the data',
        'precedents': [p for p in PRECEDENTS if issue_type in p['issue_types']],
        'source': f'{HOW} "Rules that hold for most cases"',
    })
    return rules


def policy_for(issue_type, property_id=None):
    """Return scope, teams, SLA, approval rules and guest-wording guardrails as plain JSON data.

    Returns None for an unknown issue type. property_id may be a property resourceId,
    idReference, pmsId, or a unit's pmsId; an unknown property simply gets no per-owner limit.
    """
    book = playbook(issue_type)
    if not book:
        return None
    key = book['issue_type']
    entry = POLICY[key]
    prop = _property(property_id)
    return {
        'issue_type': key,
        'playbook_id': book['id'],
        'property': {'id': prop['resourceId'], 'name': prop['name']} if prop else None,
        'scope': {'default': entry['scope']['default'], 'wider': [dict(w) for w in entry['scope']['wider']]},
        'teams': list(entry['teams']),
        'process_documented': entry['process_documented'],
        'default_priority': book['escalation']['priority'],
        'sla': dict(SLA_TARGETS),
        'sla_source': f'{HOW} "Rules that hold for most cases"',
        'approval_rules': _approval_rules(key, prop),
        'guardrails': list(GUARDRAILS),
        'sources': list(entry['sources']),
    }
