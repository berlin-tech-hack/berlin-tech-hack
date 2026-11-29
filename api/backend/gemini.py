"""Gemini REST API over urllib: one generateContent call, no SDK."""
import json
import os
import urllib.request

API = 'https://generativelanguage.googleapis.com/v1beta/models/'
# Same request and response shape; Google Cloud credits pay for calls here, not for calls to the AI Studio endpoint.
VERTEX_API = 'https://aiplatform.googleapis.com/v1/publishers/google/models/'
# Picked from the key's model list on 29 Nov 2026: gemini-3.5-flash answers in about two seconds,
# while gemini-3.7-flash, gemini-3.8-flash and gemini-flash-latest did not answer within two minutes.
DEFAULT_MODEL = 'gemini-3.5-flash'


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
    vertex_key = os.getenv('VERTEX_API_KEY', '').strip()
    request = urllib.request.Request(
        (VERTEX_API if vertex_key else API) + name + ':generateContent', data=json.dumps(body).encode(), method='POST',
        headers={'Content-Type': 'application/json', 'x-goog-api-key': vertex_key or os.environ['GEMINI_API_KEY']},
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
