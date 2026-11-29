"""Gemini REST API over urllib: one generateContent call, no SDK."""
import json
import os
import subprocess
import time
import urllib.request

API = 'https://generativelanguage.googleapis.com/v1beta/models/'
# Same request and response shape; Google Cloud credits pay for calls here, not for calls to the AI Studio endpoint.
VERTEX_API = 'https://aiplatform.googleapis.com/v1/publishers/google/models/'
# Picked from the key's model list on 29 Nov 2026: gemini-3.5-flash answers in about two seconds,
# while gemini-3.7-flash, gemini-3.8-flash and gemini-flash-latest did not answer within two minutes.
DEFAULT_MODEL = 'gemini-3.5-flash'


_token = {'value': None, 'at': 0.0}


def _vertex_token():
    # The project's org policy forbids API keys, so Vertex calls use an OAuth token: from the shared
    # service-account key in Doppler, so teammates need no gcloud login, else from the local gcloud login.
    # Tokens last an hour; refreshing at 45 minutes keeps one from expiring mid-request.
    if not _token['value'] or time.time() - _token['at'] > 45 * 60:
        key = os.getenv('GOOGLE_APPLICATION_CREDENTIALS_JSON', '').strip()
        if key:
            from google.auth.transport.requests import Request
            from google.oauth2 import service_account
            credentials = service_account.Credentials.from_service_account_info(
                json.loads(key), scopes=['https://www.googleapis.com/auth/cloud-platform'])
            credentials.refresh(Request())
            _token['value'] = credentials.token
        else:
            command = ['gcloud', 'auth', 'print-access-token']
            account = os.getenv('VERTEX_ACCOUNT', '').strip()
            if account:
                command.append('--account=' + account)
            _token['value'] = subprocess.run(command, capture_output=True, text=True, check=True).stdout.strip()
        _token['at'] = time.time()
    return _token['value']


def model():
    return os.getenv('ARBIO_COPILOT_MODEL', '').strip() or DEFAULT_MODEL


def generate(contents, *, system=None, schema=None, tools=None, model_name=None, timeout=30):
    """Return the raw generateContent response. contents is a prompt string or a Gemini contents list.

    schema asks for JSON matching it; tools passes function declarations through unchanged.
    """
    name = model_name or model()
    if isinstance(contents, str):
        contents = [{'role': 'user', 'parts': [{'text': contents}]}]
    config = {}
    # Default thinking adds seconds a waiting guest or staff member does not have.
    if name.startswith('gemini-3'):
        config['thinkingConfig'] = {'thinkingLevel': 'low'}
    if schema:
        config.update(responseMimeType='application/json', responseSchema=schema)
    body = {'contents': contents, 'generationConfig': config}
    if system:
        body['systemInstruction'] = {'parts': [{'text': system}]}
    if tools:
        body['tools'] = tools
    vertex_project = os.getenv('VERTEX_PROJECT', '').strip()
    vertex_key = os.getenv('VERTEX_API_KEY', '').strip()
    if vertex_project:
        url = f'https://aiplatform.googleapis.com/v1/projects/{vertex_project}/locations/global/publishers/google/models/'
        auth = {'Authorization': 'Bearer ' + _vertex_token()}
    elif vertex_key:
        url, auth = VERTEX_API, {'x-goog-api-key': vertex_key}
    else:
        url, auth = API, {'x-goog-api-key': os.environ['GEMINI_API_KEY']}
    request = urllib.request.Request(
        url + name + ':generateContent', data=json.dumps(body).encode(), method='POST',
        headers={'Content-Type': 'application/json', **auth},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def parts(response):
    candidates = response.get('candidates') or [{}]
    return (candidates[0].get('content') or {}).get('parts') or []


def output_json(response):
    return json.loads(''.join(part.get('text', '') for part in parts(response) if not part.get('thought')))


def usage(response):
    meta = response.get('usageMetadata') or {}
    return {'model_version': response.get('modelVersion'), 'prompt_tokens': meta.get('promptTokenCount'),
            'output_tokens': meta.get('candidatesTokenCount'), 'thinking_tokens': meta.get('thoughtsTokenCount')}
