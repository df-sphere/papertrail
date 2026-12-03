"""Retain old conversations while importing one chronological stream per room."""
import uuid
from django.db import migrations
from django.utils import timezone
from django.utils.dateparse import parse_datetime


def migrate_messages(apps, schema_editor):
    alias=schema_editor.connection.alias
    Room=apps.get_model('workspace','GeneralRoom')
    Member=apps.get_model('workspace','RoomMember')
    Membership=apps.get_model('workspace','Membership')
    Thread=apps.get_model('workspace','RoomThread')
    Message=apps.get_model('workspace','RoomMessage')
    Mention=apps.get_model('workspace','RoomMention')
    for room in Room.objects.using(alias).iterator():
        if not room.description:
            room.description=f"Discussion about {room.title}."
            room.save(using=alias,update_fields=["description"])
        # Preserve existing access only. Future paper members require an explicit invite.
        for member in Membership.objects.using(alias).filter(paper_id=room.paper_id,user__is_active=True):
            Member.objects.using(alias).get_or_create(room_id=room.pk,user_id=member.user_id,defaults={'actor':{'kind':'migration','label':'Existing paper access'}})
        source=[]
        for thread in Thread.objects.using(alias).filter(room_id=room.pk).iterator():
            for position,comment in enumerate(thread.comments):
                stamp=parse_datetime(str(comment.get('created_at',''))) or thread.created_at
                if timezone.is_naive(stamp): stamp=timezone.make_aware(stamp)
                source.append((stamp,str(thread.pk),position,thread,comment))
        source.sort(key=lambda entry:entry[:3])
        roots={}
        for sequence,(stamp,_,position,thread,comment) in enumerate(source,1):
            legacy=str(comment.get('id',''))[:36]
            identity=uuid.uuid5(thread.pk,legacy or str(position))
            # The first comment is the historical conversation root. Older
            # replies did not identify an individual replied-to message.
            reply=roots.get(thread.pk) if position else None
            row=Message.objects.using(alias).create(id=identity,room_id=room.pk,sequence=sequence,
                body=comment.get('body',''),actor=comment.get('actor',{}),created_at=stamp,
                legacy_thread_id=thread.pk,legacy_comment_id=legacy,reply_to_id=reply)
            if not position: roots[thread.pk]=row.pk
            recipient=comment.get('recipient',{})
            if recipient.get('kind') in ('user','agent') and recipient.get('id'):
                Mention.objects.using(alias).create(message_id=row.pk,recipient_id=recipient['id'],recipient=recipient,
                    resolved=thread.resolved)


def reverse_if_empty(apps, schema_editor):
    from django.db.migrations.exceptions import IrreversibleError
    for name in ('RoomMember','RoomMessage','RoomMention','RoomAttachment','RoomAccessRequest'):
        if apps.get_model('workspace',name).objects.using(schema_editor.connection.alias).exists():
            raise IrreversibleError('Chat data exists. Restore a database backup instead of discarding room history.')


class Migration(migrations.Migration):
    dependencies=[('workspace','0022_room_chat_stream')]
    # Reversal would discard newly sent chat records; do not silently undo it.
    operations=[migrations.RunPython(migrate_messages, reverse_if_empty)]
