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
        },
        {
            'id': 'retest_connection',
            'instruction': 'Ask the guest to reconnect to Wi-Fi and test a normal webpage. Ask explicitly whether the connection now works.',
            'allowed_outcomes': ('resolved', 'unresolved'),
        },
    ),
    'escalation': {
        'team': 'maintenance',
        'priority': 'normal',
        'reason': 'Wi-Fi remained unavailable after the reviewed safe troubleshooting steps.',
    },
}

PLAYBOOKS = {'wifi': WIFI_PLAYBOOK}


def playbook(issue_type):
    """Return an allowlisted playbook, accepting a few voice-friendly aliases."""
    key = str(issue_type or '').strip().casefold().replace('-', '').replace(' ', '')
    if key in ('wifi', 'wlan', 'internet', 'wificonnectivity'):
        return WIFI_PLAYBOOK
    return None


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
