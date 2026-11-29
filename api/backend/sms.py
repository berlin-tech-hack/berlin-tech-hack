"""Guest texts through the Vonage SMS API. Never raises into a call and never logs a message or a full number."""
import base64
import json
import os
import urllib.parse
import urllib.request

URL = 'https://rest.nexmo.com/sms/json'


def mask(number):
    digits = ''.join(c for c in str(number or '') if c.isdigit())
    return '***' + digits[-4:] if digits else None


def send_sms(phone, text):
    """Returns {'sent': bool, 'to': masked or None, 'error': code}; error is absent when sent."""
    key, secret = os.getenv('VONAGE_API_KEY', '').strip(), os.getenv('VONAGE_API_SECRET', '').strip()
    if not key or not secret:
        return {'sent': False, 'to': None, 'error': 'sms_not_configured'}
    # Live demos must reach our own phone, never a fictional guest's number.
    to = ''.join(c for c in os.getenv('VONAGE_DEMO_TO', '').strip() or str(phone or '') if c.isdigit())
    if not 7 <= len(to) <= 15:
        return {'sent': False, 'to': None, 'error': 'phone_unavailable'}
    form = {'from': os.getenv('VONAGE_FROM', '').strip() or 'Arbio', 'to': to, 'text': text}
    if not text.isascii():
        form['type'] = 'unicode'
    request = urllib.request.Request(
        URL, data=urllib.parse.urlencode(form).encode(),
        headers={'Authorization': 'Basic ' + base64.b64encode(f'{key}:{secret}'.encode()).decode(),
                 'Content-Type': 'application/x-www-form-urlencoded'})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status = str(json.load(response)['messages'][0]['status'])
    except Exception:
        return {'sent': False, 'to': mask(to), 'error': 'sms_send_failed'}
    # Vonage answers HTTP 200 even for a rejected message; only status "0" means accepted.
    if status != '0':
        return {'sent': False, 'to': mask(to), 'error': 'vonage_status_' + status}
    return {'sent': True, 'to': mask(to)}
