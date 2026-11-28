"""Reviewed, deterministic support playbooks exposed to the voice agent."""


WIFI_PLAYBOOK = {
    'id': 'wifi_connectivity_v1',
    'issue_type': 'wifi',
    'version': 1,
    'title': 'Wi-Fi connectivity',
    'goal': 'Restore the verified guest’s connection without exposing credentials or opening equipment.',
    'steps': (
        {
            'id': 'confirm_scope',
            'instruction': 'Ask whether the problem affects one device or every device in the apartment.',
            'allowed_outcomes': ('one_device', 'all_devices', 'unknown'),
        },
        {
            'id': 'confirm_ssid',
            'instruction': 'Ask the guest to open Wi-Fi settings and confirm the selected network is “{ssid}”. Never provide or request the Wi-Fi password.',
            'allowed_outcomes': ('correct_ssid', 'switched_to_correct_ssid', 'cannot_connect', 'ssid_unavailable'),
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
        'pests_or_biohazard': {'priority': 'high'},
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
    for event in events:
        if event.get('event_type') == 'playbook_step':
            policy.update(overrides.get(event.get('payload', {}).get('outcome'), {}))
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
