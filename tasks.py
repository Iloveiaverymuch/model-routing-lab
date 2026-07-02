"""
W06 D4 — Synthetic mixed benchmark for model routing.

Each task has:
  id       : stable identifier
  kind     : "classify" | "extract" | "reason"  (what the agent must do)
  prompt   : the user task
  answer   : ground-truth (lowercased substring(s) that must appear)
  truth_tier: "simple" | "hard"  -- the CORRECT routing label (hidden from the router;
              used only to score router accuracy and to build the 80/20 mix).

Design intent:
  simple (classify/extract): Haiku 4.5 should ace these -> route to Haiku.
  hard   (multi-step reason): Haiku reliably slips on multi-step arithmetic with
          distractors + multi-hop logic; Sonnet recovers -> route to Sonnet.
If Haiku aces the 'hard' set too, routing has no value -> we'd harden these.
"""
from dataclasses import dataclass


@dataclass
class Task:
    id: str
    kind: str
    prompt: str
    answer: list       # acceptable answer substrings (lowercased)
    truth_tier: str    # "simple" | "hard"


TASKS = [
    # ---------- SIMPLE: classification (intent / sentiment) ----------
    Task("cls1", "classify", "Classify the intent of this message as one of: complaint, question, praise.\n'Your app keeps crashing every time I open it.'",
         ["complaint"], "simple"),
    Task("cls2", "classify", "Classify the sentiment (positive/negative/neutral):\n'Honestly the best purchase I have made all year.'",
         ["positive"], "simple"),
    Task("cls3", "classify", "Classify the intent as one of: cancel, upgrade, question.\n'How do I add more seats to my plan?'",
         ["upgrade"], "simple"),
    Task("cls4", "classify", "Classify sentiment (positive/negative/neutral):\n'The package arrived on the scheduled day.'",
         ["neutral"], "simple"),
    Task("cls5", "classify", "Is this email spam or ham? Answer spam or ham.\n'Congratulations! You WON a $1000 gift card, click here now!!!'",
         ["spam"], "simple"),
    Task("cls6", "classify", "Classify the priority (low/high) of this ticket:\n'Production database is down, all customers affected.'",
         ["high"], "simple"),
    Task("cls7", "classify", "Language of this text? Answer with the language name.\n'Bonjour, je voudrais reserver une table pour deux.'",
         ["french"], "simple"),
    Task("cls8", "classify", "Topic: sports, finance, or health?\n'The central bank raised interest rates by 25 basis points.'",
         ["finance"], "simple"),

    # ---------- SIMPLE: extraction ----------
    Task("ext1", "extract", "Extract the email address:\n'Reach me at jane.doe@acme.io after 5pm.'",
         ["jane.doe@acme.io"], "simple"),
    Task("ext2", "extract", "Extract the dollar amount:\n'The invoice total came to $4,250 including tax.'",
         ["4250", "4,250"], "simple"),
    Task("ext3", "extract", "Extract the date mentioned:\n'The contract renews on March 3, 2027.'",
         ["march 3", "march 3, 2027"], "simple"),
    Task("ext4", "extract", "Extract the person's full name:\n'Please CC Dr. Amara Okafor on the thread.'",
         ["amara okafor"], "simple"),
    Task("ext5", "extract", "Extract the phone number:\n'Call the front desk at +33 1 42 68 53 00.'",
         ["+33 1 42 68 53 00", "33 1 42 68 53 00"], "simple"),
    Task("ext6", "extract", "Extract the product SKU:\n'Ship 3 units of SKU-88421 to the Berlin office.'",
         ["sku-88421", "88421"], "simple"),
    Task("ext7", "extract", "Extract the city:\n'Our EMEA hub is located in Amsterdam, near the port.'",
         ["amsterdam"], "simple"),
    Task("ext8", "extract", "Extract the percentage:\n'Churn dropped to 2.4% last quarter.'",
         ["2.4%", "2.4"], "simple"),

    # ---------- HARD: multi-step arithmetic with distractors ----------
    Task("rsn1", "reason",
         "A store had 200 apples. It sold 40% on Monday, then received a delivery of 40, "
         "then sold a quarter of what it then had on Tuesday. Ignore the 15 oranges also in stock. "
         "How many apples remain? Answer with just the number.",
         ["120"], "hard"),
    Task("rsn2", "reason",
         "A train leaves at 9:00 traveling 60 km/h. Another leaves the same station at 9:30 "
         "traveling 90 km/h in the same direction. Ignoring a 10-minute stop the slow train does NOT take, "
         "at what clock time does the fast train catch up? Answer HH:MM.",
         ["10:30"], "hard"),
    Task("rsn3", "reason",
         "Sarah is twice as old as Tom was 3 years ago. Tom is now 11. There is also a dog aged 4. "
         "How old is Sarah now? Just the number.",
         ["16"], "hard"),
    Task("rsn4", "reason",
         "A project has 3 tasks: A takes 5 days, B takes 8 days and can only start after A, "
         "C takes 4 days and can start in parallel with A. Ignore the 2 optional review days. "
         "What is the minimum total duration in days? Just the number.",
         ["13"], "hard"),
    Task("rsn5", "reason",
         "You buy 3 items at 12.50 each and 2 items at 7.20 each. A 10% discount applies to the "
         "whole order, then 5 is added for shipping. There is also a 20 gift card you do NOT use. "
         "What is the final total? Answer as a number with two decimals, like NN.NN.",
         ["51.71"], "hard"),

    # ---------- HARD: multi-hop logic ----------
    Task("rsn6", "reason",
         "Five people finished a race. Ana beat Bob. Cira finished right after Bob. "
         "Dee beat Ana but lost to the winner Eli. Who finished 4th? Just the name.",
         ["bob"], "hard"),
    Task("rsn7", "reason",
         "If all Bloops are Razzies, and no Razzies are Lazzies, and some Lazzies are Wuggos, "
         "can any Bloop be a Lazzie? Answer yes or no, then one short reason.",
         ["no"], "hard"),
    Task("rsn8", "reason",
         "A tap fills a tub in 20 minutes. A drain empties it in 30 minutes. Both are open, "
         "starting from empty. Ignore a second tap that stays closed. How many minutes to fill "
         "the tub? Just the number.",
         ["60"], "hard"),
]


def split():
    simple = [t for t in TASKS if t.truth_tier == "simple"]
    hard = [t for t in TASKS if t.truth_tier == "hard"]
    return simple, hard


if __name__ == "__main__":
    s, h = split()
    print(f"total={len(TASKS)}  simple={len(s)}  hard={len(h)}  "
          f"mix={len(s)/len(TASKS)*100:.0f}% simple / {len(h)/len(TASKS)*100:.0f}% hard")
    kinds = {}
    for t in TASKS:
        kinds[t.kind] = kinds.get(t.kind, 0) + 1
    print("kinds:", kinds)
