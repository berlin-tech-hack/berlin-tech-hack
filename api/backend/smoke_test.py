"""Run while MCP is running. Uses actual imported fictional data and no phone minutes."""
import asyncio
import json
import uuid
from datetime import date
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
import os
from config import DATA, required

def unpack(result):
    if result.isError: raise RuntimeError(str(result.content))
    if result.structuredContent is not None: return result.structuredContent
    return json.loads(result.content[0].text)

async def main():
    snapshot=date.fromisoformat(json.loads((DATA/'_meta.json').read_text())['snapshotAt'][:10])
    units={r['resourceId']:r for r in json.loads((DATA/'units.json').read_text())}
    candidates=[r for r in json.loads((DATA/'reservations.json').read_text()) if r.get('isCurrent') is True and r['lifecycleState'] not in ('completed','cancelled','canceled') and date.fromisoformat(r['arrivalDate'])<=snapshot<=date.fromisoformat(r['departureDate']) and r.get('guest',{}).get('lastName')]
    if not candidates: raise RuntimeError('No active mock bookings found')
    candidates.sort(key=lambda r: (not bool((units[r['unitResourceId']].get('profile') or {}).get('wifiDetails')),r['resourceId']))
    booking=candidates[0]; ref=booking.get('channelReservationId') or booking['externalId'] or booking['resourceId']; surname=booking['guest']['lastName']
    url=f"http://127.0.0.1:{os.getenv('MCP_PORT','8000')}/mcp"
    headers={'Authorization':'Bearer '+required('MCP_API_TOKEN'),'X-Arbio-Call-Id':uuid.uuid4().hex}
    async with streamablehttp_client(url,headers=headers) as (read,write,_):
        async with ClientSession(read,write) as session:
            await session.initialize()
            names={t.name for t in (await session.list_tools()).tools}
            assert {
                'verify_guest','get_reservation','get_apartment','get_wifi_credentials',
                'get_guest_access_instructions','get_lock_status','get_backup_key','search_knowledge',
                'handoff_guest_question',
                'start_support_case','record_case_step','resolve_case','escalate_case',
                'queue_guest_update','get_case_status','send_guest_sms',
            }<=names,names
            assert not unpack(await session.call_tool('get_apartment',{}))['ok']
            assert not unpack(await session.call_tool('get_wifi_credentials',{}))['ok']
            assert not unpack(await session.call_tool('verify_guest',{'booking_reference':ref,'last_name':'not-the-guest'}))['ok']
            assert unpack(await session.call_tool('verify_guest',{'booking_reference':ref,'last_name':surname}))['ok']
            for name,args in [('get_reservation',{}),('get_apartment',{}),('search_knowledge',{'query':'wifi router heating'})]:
                result=unpack(await session.call_tool(name,args)); assert result['ok'],result
                print(name,json.dumps(result,ensure_ascii=False))
            wifi=unpack(await session.call_tool('get_wifi_credentials',{}))
            assert wifi['ok'] and wifi['network'] and wifi['password']
            access=unpack(await session.call_tool('get_guest_access_instructions',{}))
            assert access['ok'],access
            locks=unpack(await session.call_tool('get_lock_status',{}))
            assert locks['ok'] and locks['is_live'] is False,locks
            print('verified guest-scoped credentials and lock snapshot (values redacted)')
    # A separate call must not inherit the verified reservation.
    headers['X-Arbio-Call-Id']=uuid.uuid4().hex
    async with streamablehttp_client(url,headers=headers) as (read,write,_):
        async with ClientSession(read,write) as session:
            await session.initialize()
            assert not unpack(await session.call_tool('get_reservation',{}))['ok']
    print('MCP smoke test passed. Fictional guest for phone demo:')
    print('Booking reference:',ref,'| Surname:',surname,'| Unit:',booking['listingName'])

if __name__=='__main__': asyncio.run(main())
