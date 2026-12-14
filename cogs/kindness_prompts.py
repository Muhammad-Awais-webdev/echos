"""Large rotating prompt pool for Echo's wholesome game."""
import random
from collections import deque

PROMPTS = (
    "Tell someone one specific thing you appreciate about them.",
    "Send a friend a song that reminded you of them.",
    "Thank someone who usually works behind the scenes.",
    "Leave an encouraging comment on something someone made.",
    "Offer to take one small chore off someone's plate.",
    "Check in with someone you have not heard from lately.",
    "Ask someone how their day is going, then give them your full attention.",
    "Share credit with someone who helped you reach a goal.",
    "Invite someone quiet into a conversation.",
    "Celebrate a small win with someone who is working toward it.",
    "Send a message that says, 'I am glad you are here.'",
    "Make space for someone to speak without interrupting.",
    "Recommend a book, show, or game you think someone would enjoy.",
    "Compliment someone's effort rather than the outcome.",
    "Ask a friend what kind of support would help today.",
    "Tell someone about a moment when they made your day better.",
    "Offer to proofread or review something for a friend.",
    "Share a useful resource with someone who could use it.",
    "Welcome someone new and help them find their way around.",
    "Reply to a message you have been meaning to answer.",
    "Leave a kind note for someone to find later.",
    "Ask someone about a hobby they love and listen to the answer.",
    "Thank a teacher, mentor, moderator, or organizer.",
    "Offer reassurance to someone who is learning something new.",
    "Tell a friend one quality you admire in them.",
    "Help someone break a large task into one easy first step.",
    "Send congratulations for an achievement, however small.",
    "Ask before giving advice, then respect the answer.",
    "Use someone's name when you thank them.",
    "Give someone permission to take a break without feeling guilty.",
    "Point out a strength you noticed in someone recently.",
    "Choose patience in one frustrating moment today.",
    "Ask someone what they are looking forward to.",
    "Thank someone for being honest with you.",
    "Offer to listen without trying to solve the problem.",
    "Recognize someone who helped create a good atmosphere.",
    "Give someone a sincere compliment and let it stand on its own.",
    "Ask a friend what they have been enjoying lately.",
    "Thank someone for a kindness they may not realize you noticed.",
    "Do one small helpful thing before anyone has to ask.",
    "Share an opportunity with someone who would be a good fit.",
    "Tell someone that their progress is visible, even if it feels slow.",
    "Acknowledge the work behind a finished project.",
    "Send a supportive message without expecting an immediate reply.",
    "Leave a space a little better for the next person.",
    "Remind someone that needing help does not make them a burden.",
    "Share a favorite recipe, playlist, or routine with someone curious.",
    "Encourage someone to take credit for their own work.",
    "Ask someone what they need before assuming.",
    "Tell someone you are proud of the way they handled a hard moment.",
    "Offer a warm welcome back to someone returning after time away.",
    "Give someone a chance to choose what you do together.",
    "Tell someone the positive difference they make in a group.",
    "Offer a practical kindness that saves someone a few minutes.",
    "Remember a detail someone shared and ask how it turned out.",
    "Make one generous assumption before reacting to a mistake.",
    "Share an encouraging story about getting through a similar challenge.",
    "Tell someone that their presence makes a difference.",
    "Do something kind for your future self and leave it ready.",
    "Give someone an unhurried moment of your attention.",
    "Welcome a question that someone may have been nervous to ask.",
    "Share a little optimism with someone who is waiting for an answer.",
    "Ask someone what would make today feel a little easier.",
    "Thank a service worker and be specific about what they did well.",
    "Offer encouragement before a presentation, exam, shift, or appointment.",
    "Invite someone to join a low-pressure activity.",
    "Ask someone what they are proud of this week.",
    "Tell someone what you learned from them.",
    "Share a small comfort with someone having a difficult day.",
    "Offer to celebrate someone else's good news before sharing your own.",
    "Ask a colleague or friend what they are enjoying lately.",
    "Tell someone you believe they can handle the next step.",
    "Thank someone for making a space feel safe or welcoming.",
    "Share a compliment about someone with the person who inspired it.",
    "Offer to carry, fetch, explain, or set up one small thing.",
    "Thank someone for a conversation that stayed with you.",
    "Notice who has not been included and make room for them.",
    "Send a message that will make a friend smile.",
)

_remaining = deque()


def next_prompt(previous=None):
    """Draw without repeats until every prompt has appeared."""
    if not _remaining:
        values = list(PROMPTS)
        if previous in values and len(values) > 1:
            values.remove(previous)
        random.shuffle(values)
        _remaining.extend(values)
    prompt = _remaining.popleft()
    if prompt == previous and _remaining:
        _remaining.append(prompt)
        prompt = _remaining.popleft()
    return prompt
