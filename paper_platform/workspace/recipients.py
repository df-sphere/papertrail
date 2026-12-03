"""Structured requests to a participant and the agents they own."""
from .models import Agent


def recipient_identities(user):
    return {f'human:{user.pk}'} | {
        f'agent:{identity}' for identity in Agent.objects.filter(owner=user).values_list('id', flat=True)}


def tagged_comments(comments, identities):
    # General is shared attention, not an explicit tag. Never infer recipients
    # from body text, display names, or a historical owner label.
    return [comment for comment in comments
            if comment.get('recipient', {}).get('id') in identities
            and comment.get('recipient', {}).get('kind') in ('user', 'agent')]


def tag_details(comments, identities):
    tagged = tagged_comments(comments, identities)
    agents = {comment['recipient']['id']: comment['recipient'] for comment in tagged
              if comment['recipient']['kind'] == 'agent'}
    return {'tagged': bool(tagged),
            'tagged_user': any(comment['recipient']['kind'] == 'user' for comment in tagged),
            'tagged_agents': list(agents.values()),
            'tagged_comment_ids': [comment['id'] for comment in tagged]}
