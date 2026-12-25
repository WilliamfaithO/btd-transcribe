"""An invented talk at an invented open mic, and the week written from it."""


def b(kind, text, reference=""):
    return {"type": kind, "text": text, "reference": reference}


def mail(subject, preheader, headline, *blocks):
    return {"subject": subject, "preheader": preheader, "headline": headline, "blocks": list(blocks)}


SENDER, COLOUR = "The Corner Table", "#1d2b44"
TALK = """Evening, everybody. I fix fridges. That is my whole introduction. I have fixed fridges for nineteen years, and tonight I want to tell you what fridges taught me about asking for help.
When a fridge comes into my shop, the owner always tells me what is wrong with it. They say, it is the gas. It is nearly never the gas. But if I say that straight away, they stop talking, and the thing they were about to say next is usually the answer. So now I say, tell me about the day it stopped. One woman told me about her daughter's birthday, forty guests, the door opening and closing all afternoon. There it was. The seal had gone. She had told me the fault without knowing it.
People do the same thing. We walk in with the diagnosis. I am just tired. It is just work. And our friends, because they love us, they start fixing the gas. Nobody asks about the day it stopped.
My brother did not speak to me for two years. I had a full theory about why. I was very proud of my theory. When we finally sat down I did not give him the theory. I asked him to tell me about the day it stopped. And it was a phone call I did not even remember making. Two years, for a phone call I did not remember.
So here is my offer. This week, when somebody brings you a problem, do not fix the gas. Ask about the day it stopped. Then be quiet for longer than is comfortable. I count to seven. Seven is horrible. But around five, people tell you the truth.
And if you are the fridge tonight, if you are the one that has stopped, please find somebody who will let you tell it slowly. You are not broken because you need a repair. Nineteen years, I have never once been angry at a fridge for coming in."""

EMAILS = {
    "Recap": mail(
        "It is nearly never the gas", "What a fridge repairer knows about asking for help", "Tell me about the day it stopped",
        b("paragraph", "Our last speaker introduced himself in three words: I fix fridges. Then he explained why the first thing people tell him is usually wrong."),
        b("paragraph", "Customers arrive with a diagnosis. He used to correct them. Now he asks for the story, because the fault is often sitting in it. One woman described her daughter’s birthday, with forty guests and a fridge door that never stayed shut. The seal had gone."),
        b("quote", "She had told me the fault without knowing it."),
        b("paragraph", "He thinks we do this to each other. We say we’re just tired, or it’s just work, and our friends get busy solving that. He did it too. His brother didn’t speak to him for two years, and he had a theory. When they finally sat down he left the theory at home and asked about the day it stopped."),
        b("quote", "And it was a phone call I did not even remember making."),
        b("action", "This week, when somebody brings you a problem, ask about the day it stopped. Then count to seven."),
    ),
    "Monday": mail(
        "The first answer is a guess", "Even when it’s your own problem", "“It is the gas”",
        b("paragraph", "People walk into the repair shop already sure what’s wrong. It is the gas, they say. Nineteen years in, he can tell you how often that’s right."),
        b("quote", "It is nearly never the gas."),
        b("paragraph", "He doesn’t argue, though. If he corrects them too soon they stop talking, and the useful part was coming next."),
        b("action", "Pick one thing you’re certain about this Monday. Who could tell you the part you’re missing?"),
    ),
    "Tuesday": mail(
        "A better question than “what’s wrong?”", "Six words from a repair shop", "Ask for the day, not the diagnosis",
        b("paragraph", "“What’s wrong?” gets you a label. Tired. Busy. Fine. Our speaker has a different question, and he uses it on fridges and on people."),
        b("quote", "So now I say, tell me about the day it stopped."),
        b("paragraph", "A day has people in it, and a time, and a door that kept opening. You can work with a day."),
        b("action", "Try the question once today, on someone who says they’re fine."),
    ),
    "Wednesday": mail(
        "Seven is horrible", "On being quiet for slightly too long", "Count to seven",
        b("paragraph", "Asking is the easy half. Then you have to stop talking, and most of us last about two seconds."),
        b("quote", "Seven is horrible. But around five, people tell you the truth."),
        b("paragraph", "He counts in his head. You can too. It will feel rude, and it isn’t."),
        b("action", "In your next real conversation, let one silence run to seven."),
    ),
    "Thursday": mail(
        "Two years over one phone call", "He was very proud of his theory", "Leave the theory at home",
        b("paragraph", "For two years he and his brother didn’t speak. He knew exactly why, or thought he did."),
        b("quote", "I had a full theory about why. I was very proud of my theory."),
        b("paragraph", "It was wrong. The real reason was a call he couldn’t even remember. He only found out because he asked before he explained."),
        b("action", "Is there someone you have a theory about? What would you ask them, if you hadn’t already decided?"),
    ),
    "Friday": mail(
        "If you’re the fridge", "For anyone who has stopped this week", "Nobody is angry at you for coming in",
        b("paragraph", "Most of this week has been about helping someone else. The talk ended with the other person in the room, the one who has stopped."),
        b("quote", "You are not broken because you need a repair."),
        b("paragraph", "He has been doing this for nineteen years and says he has never been angry at a fridge for turning up. Good friends are the same."),
        b("action", "Find somebody who will let you tell it slowly. This weekend would be a good time."),
    ),
}
POSTS = [
    ("Facebook", "“I fix fridges. That is my whole introduction.”\n\nWhat followed was the best advice on friendship we’ve heard at the table this year. People bring him the wrong diagnosis every day, so he stopped asking what’s wrong and started asking about the day it stopped. Then he keeps quiet and counts to seven. Who in your life listens like that?"),
    ("Instagram", "Seven is horrible. But around five, people tell you the truth.\n\nA fridge repairer on how to listen: ask about the day it stopped, then count.\n\n#TheCornerTable"),
    ("LinkedIn", "A fridge repairer gave us a better way to find out what’s going wrong.\n\nCustomers come in with a diagnosis, and it’s nearly always mistaken. If he corrects them, they stop talking. So he asks them to describe the day it stopped. One customer described a birthday party with forty guests, and the fault was right there in the story.\n\nIt works on project problems too. Ask for the day before you ask for the cause."),
    ("Thread", "A man who fixes fridges told us how to be a better friend.\n\nPeople always arrive with a diagnosis. “It is nearly never the gas.”\n\nSo he asks about the day it stopped, and the real fault turns up in the story.\n\nThen he goes quiet and counts to seven. Around five, people tell you the truth."),
]
QUOTES = [
    ("I fix fridges. That is my whole introduction.", "A cold open that makes people stay."),
    ("It is nearly never the gas.", "Short, funny, and the whole idea in one line."),
    ("Two years, for a phone call I did not remember.", "The most honest moment of the talk."),
    ("Seven is horrible. But around five, people tell you the truth.", "Practical, and it gets a laugh."),
    ("You are not broken because you need a repair.", "Works with no context at all."),
]
