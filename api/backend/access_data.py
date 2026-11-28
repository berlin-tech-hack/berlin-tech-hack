"""Pure transformations for reservation-scoped access data."""


def reservation_entry_guides(conversations):
    """Extract only guest-facing access lines from the latest sent check-in message."""
    guides={}
    allowed=('Address:','Building door code:','Key box ','Keys:',
             'Your personal code for all doors:','1. ','2. ','3. ','4. ')
    for conversation in conversations:
        reservation_id=str(conversation.get('reservationResourceId') or '')
        if not reservation_id: continue
        candidates=[]
        for message in conversation.get('messages') or []:
            body=str(message.get('body') or '')
            if message.get('isIncoming') or message.get('status') not in (None,'sent'):
                continue
            lines=[line.strip() for line in body.splitlines() if line.strip().startswith(allowed)]
            if lines:
                candidates.append((str(message.get('createdAt') or message.get('sentAt') or ''),str(message.get('id') or ''),lines))
        if candidates:
            sent_at,message_id,lines=max(candidates,key=lambda item:item[0])
            guides[reservation_id]={
                'resourceId':'guide-'+reservation_id,
                'reservationResourceId':reservation_id,
                'lines':lines,
                'sourceMessageId':message_id,
                'sentAt':sent_at,
            }
    return list(guides.values())
