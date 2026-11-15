"""Scripted sim runs for the stage demo. A task that matches a scenario gets a fixed plan, facts, verification
results and brief; any other task keeps the random sim content. Still a simulation: the UI shows a Simulated
pill and every scripted brief carries TAG."""
import asyncio
import os
import random
from urllib.parse import quote_plus, urlparse

TAG = "_Simulated demo run: scripted content._"

# same values as calibration.DEFAULTS, so a demo quote equals the live product's uncalibrated quote
CAL = {"plan": 6.0, "subagent": 25.0, "lead": 8.0, "verify": 15.0, "synth": 20.0,
       "critique": 10.0, "revise": 15.0, "draft": 10.0, "deliver": 2.0}
CAP = 8
# upper bounds stay under each stage's cut (CAL x SAFETY), so the engine never drops a scripted step by accident
DELAY = {"plan": (2, 4), "subagent": (14, 23), "lead": (5, 7), "verify": (9, 13), "synth": (14, 19),
         "critique": (6, 9), "revise": (10, 13), "draft": (6, 9), "deliver": (.2, .6), "fail": (3, 5)}

FAIL = None  # this question's agent fails with a simulated 429, so the swarm shows one dropped agent

GOLD = "https://goldcopd.org/"
WHO = "https://www.who.int/news-room/fact-sheets/detail/chronic-obstructive-pulmonary-disease-%28copd%29"
ELPEN = "https://www.elpen.gr/en/"
ENTERSOFT = "https://www.entersoft.eu/clients/elpen/"
CPHI = "https://www.cphi-online.com/elpen-pharmaceutical-co-inc-comp245500.html"
GULF = "https://gulfbusiness.com/en/2026/interviews/whx-2026-elpen-meas-gm-on-why-value-not-volume-will-shape-uaes-pharma-growth/"


def pm(term):
    return "https://pubmed.ncbi.nlm.nih.gov/?term=" + quote_plus(term)


async def wait(op):
    await asyncio.sleep(random.uniform(*DELAY[op]))


class Scenario:
    """rounds[0] is the plan; rounds[1:] are what the lead asks after each round. Facts: (text, url, confirm_url)."""

    def __init__(self, keys, title, min_level, reason, rounds, bottom_draft, bottom, risks, talking):
        self.keys, self.title, self.min_level, self.reason, self.rounds = keys, title, min_level, reason, rounds
        self.bottom_draft, self.bottom, self.risks, self.talking = bottom_draft, bottom, risks, talking
        self.rank = {f[0]: i for i, f in enumerate(f for r in rounds for fs in r.values() if fs for f in fs)}

    def plan(self):
        return {"questions": list(self.rounds[0]), "min_level": self.min_level, "reason": self.reason}

    def lead(self, facts):
        done = max((f.get("round", 1) for f in facts), default=1)
        return list(self.rounds[done]) if done < len(self.rounds) else []  # [] = no gaps left

    def brief(self, facts, bottom):
        if not facts:
            return None
        keep, seen = [], set()
        for f in sorted(facts, key=lambda f: (not f.get("verified"), self.rank.get(f["fact"], 999))):
            if f["fact"] not in seen:
                seen.add(f["fact"])
                keep.append(f)
        lines = [f"# {self.title}", "", TAG, "", f"**Bottom line:** {bottom}", "", "## Key facts"]
        lines += [f"- {f['fact']} ([{urlparse(f['url']).netloc.removeprefix('www.')}]({f['url']}))"
                  + (" ✓" if f.get("verified") else "") for f in keep[:7]]
        lines += ["", "## Risks and unknowns"] + [f"- {r}" for r in self.risks]
        lines += ["", "## Talking points"] + [f"{i}. {t}" for i, t in enumerate(self.talking, 1)]
        return "\n".join(lines)


SCENARIOS = [
    Scenario(
        keys=("elpen",),
        title="Elpen Pharmaceutical: news, products and partnerships",
        min_level="quick",
        reason="One company: a single round of parallel research is enough.",
        rounds=[
            {
                "Elpen Pharmaceutical company overview and history": [
                    ("Elpen describes itself as the leading Greek pharmaceutical company.", ELPEN, CPHI),
                    ("Elpen has produced medicines in Greece since 1965.",
                     "https://ellok.org/wp-content/uploads/2025/06/ELPEN-Corporate-Profile.pdf", CPHI),
                ],
                "Elpen Pharmaceutical latest news": [
                    ("Elpen Group is running a €380 million investment programme, one of the largest in the Greek "
                     "pharmaceutical industry.",
                     "https://www.naftemporiki.gr/english/2184323/elpen-investing-in-greece-selling-to-international-markets/",
                     None),
                    ("In December 2025 Elpen set up ELPEN MEA in the UAE, its first subsidiary in the Middle East and "
                     "Africa.",
                     "https://www.healthcaremea.com/2025/12/18/greek-pharma-leader-elpen-establishes-first-mea-subsidiary-in-uae/",
                     GULF),
                ],
                "Elpen Pharmaceutical therapeutic areas and products": [
                    ("Elpen's portfolio spans respiratory, cardiometabolic, cardiology, central nervous system, "
                     "infectious disease, gastrointestinal, musculoskeletal and skin care products.", ELPEN, None),
                ],
                "Elpen Elpenhaler inhaler device": [
                    ("Elpenhaler is Elpen's own internationally patented, breath-activated dry powder inhaler for "
                     "asthma and COPD.", "https://www.elpen.gr/en/article/376/elpenhaler",
                     "https://www.pharmaceutical-tech.com/products/elpen/elpenhaler"),
                ],
                "Elpen Pharmaceutical partnerships and investments": [
                    ("Through Athens LifeTech Park, Elpen plans to co-invest in companies addressing unmet medical "
                     "needs, focused on cardiometabolic and respiratory disease and oncology.",
                     "https://pharmaboardroom.com/interviews/theodore-tryfon-vp-elpen-pharmaceutical-co-ceo-elpen-group-2026/",
                     None),
                ],
                "Elpen Pharmaceutical international presence and exports": [
                    ("Elpen has exported since 1990 and its products are present in more than 90 countries.", ELPEN,
                     None),
                    ("Elpen opened its German subsidiary, ELPEN Germany, in 2012.", GULF, None),
                ],
                "Elpen Pharmaceutical sales force and commercial operations": [
                    ("290 Elpen marketing staff and medical reps reach more than 24,000 physicians and 3,500 "
                     "pharmacists across Greece.", ENTERSOFT, None),
                    ("Elpen's field teams run on Entersoft CRM and mobile sales-force software.", ENTERSOFT, None),
                ],
                "Elpen Pharmaceutical R&D and manufacturing": FAIL,
            },
            {
                "ELPEN MEA growth plans for the Middle East and Africa": [
                    ("Elpen expects its international operations to double by 2028, with the UAE as a key base.",
                     GULF, None),
                ],
                "Elpenhaler licensing for international partners": [
                    ("Elpen offers Elpenhaler products to partners for licensing in international markets.",
                     "https://www.elpen.gr/en/article/366/eykairies-adeiodothshs-elpenhaler", None),
                ],
                "Elpen Pharmaceutical headcount": [
                    ("Elpen's website cites more than 1,800 employees.", ELPEN, None),
                ],
            },
        ],
        bottom_draft="Greece's leading home-grown pharmaceutical company, making medicines since 1965 and selling in "
                     "more than 90 countries.",
        bottom="Greece's leading home-grown pharma company is pushing abroad: a €380 million investment programme and "
               "a new Middle East hub in the UAE. Respiratory is a core strength, built on its own Elpenhaler device.",
        risks=["Headcount differs by source: 1,800+ on Elpen's website, 728 in an older Entersoft case study.",
               "Country count differs by source: 90+ on Elpen's website, 60+ in another company profile.",
               "The R&D and manufacturing search failed in this run, so that area is not covered."],
        talking=["Which markets come first in the push to double international business by 2028?",
                 "Where does Elpenhaler licensing stand outside Greece?",
                 "How do reps prepare for visits across 24,000 physicians today?"],
    ),
    Scenario(
        keys=("copd", "device"),
        title="Inhaler device choice for older COPD patients",
        min_level="quick",
        reason="A focused question: a single round of parallel research is enough.",
        rounds=[
            {
                "Inhaler device selection criteria for older COPD patients": [
                    ("GOLD advises matching the inhaler device to the patient's ability to use it, and checking "
                     "technique at every visit.", GOLD, pm("inhaler device selection elderly COPD")),
                ],
                "Dry powder inhaler suitability with low inspiratory flow": [
                    ("Patients who cannot generate enough inspiratory flow may not get the full dose from a dry "
                     "powder inhaler.", pm("dry powder inhaler insufficient inspiratory flow"),
                     pm("peak inspiratory flow DPI COPD")),
                ],
                "Spacers with metered-dose inhalers in elderly patients": [
                    ("A spacer reduces the need to coordinate pressing and breathing in with a metered-dose inhaler.",
                     pm("spacer metered dose inhaler elderly coordination"), None),
                ],
                "Soft mist inhalers in older COPD patients": [
                    ("Soft mist inhalers release a slow-moving aerosol, which is easier to inhale for patients with "
                     "weak inspiratory effort.", pm("soft mist inhaler elderly COPD"), None),
                ],
                "One device type for all inhaled COPD medicines": [
                    ("Keeping all inhaled medicines on one device type is associated with fewer technique errors.",
                     pm("single device type inhaler errors COPD"), pm("same device inhaler COPD outcomes")),
                ],
                "Dexterity and cognition when choosing an inhaler": [
                    ("Hand strength, arthritis and memory problems should be assessed when choosing an inhaler for "
                     "an older patient.", pm("dexterity cognition inhaler choice elderly"), None),
                ],
            },
            {
                "Nebulisers for COPD patients who cannot use handheld inhalers": [
                    ("A nebuliser is an option for patients who cannot use any handheld inhaler correctly.",
                     pm("nebulizer COPD unable handheld inhaler"), None),
                ],
                "Reviewing inhaler choice after a COPD exacerbation": [
                    ("Inspiratory flow can drop after an exacerbation, so device suitability is worth re-checking at "
                     "discharge.", pm("peak inspiratory flow after COPD exacerbation discharge"), None),
                ],
            },
        ],
        bottom_draft="Device choice for older COPD patients should follow what the patient can physically do.",
        bottom="Pick the device the patient can actually use: check inspiratory flow, hand strength and memory, and "
               "keep all inhaled medicines on one device type.",
        risks=["Most device evidence comes from small studies; head-to-head trials in older patients are limited.",
               "Local reimbursement rules for devices were not checked in this run."],
        talking=["Which device types do your older patients struggle with most?",
                 "Would a quick inspiratory flow check fit into your clinic visit?"],
    ),
    Scenario(
        keys=("copd",),
        title="COPD inhaler adherence in older patients",
        min_level="standard",
        reason="Guideline details and study findings need a follow-up round and double-sourced facts.",
        rounds=[
            {
                "COPD inhaler technique errors in older patients": [
                    ("Studies consistently find that many COPD patients make at least one inhaler technique error, "
                     "and errors are more common with age.", pm("inhaler technique errors elderly COPD"),
                     pm("inhaler errors systematic review COPD")),
                    ("Critical inhaler errors are linked to more COPD exacerbations and hospital visits.",
                     pm("critical inhaler errors COPD exacerbations"), None),
                ],
                "COPD maintenance inhaler adherence in real-world studies": [
                    ("Real-world studies often find that fewer than half of COPD patients take maintenance inhalers "
                     "as prescribed.", pm("adherence maintenance inhaler COPD real-world"), None),
                ],
                "GOLD recommendations on reviewing inhaler technique and adherence": [
                    ("GOLD asks clinicians to check inhaler technique and adherence at follow-up before escalating "
                     "treatment.", GOLD, pm("GOLD COPD follow-up inhaler technique adherence")),
                    ("GOLD advises choosing the inhaler device to fit the patient's ability and preference.", GOLD,
                     None),
                ],
                "GOLD 2023 changes to initial COPD treatment": [
                    ("The 2023 GOLD report merged groups C and D into a single group E for patients with "
                     "exacerbations.", GOLD, pm("GOLD 2023 group E COPD")),
                    ("Since 2023, GOLD has advised against LABA+ICS in COPD; where an inhaled steroid is indicated, "
                     "LABA+LAMA+ICS is preferred.", GOLD, pm("GOLD 2023 LABA ICS triple therapy")),
                ],
                "Peak inspiratory flow and dry powder inhalers in elderly COPD": [
                    ("Dry powder inhalers depend on the patient's inspiratory flow, so patients with low peak "
                     "inspiratory flow may receive less medicine.", pm("peak inspiratory flow dry powder inhaler COPD"),
                     pm("suboptimal peak inspiratory flow DPI elderly")),
                    ("Suboptimal peak inspiratory flow is more common in older patients and after an exacerbation.",
                     pm("suboptimal peak inspiratory flow COPD older exacerbation"), None),
                ],
                "Single-inhaler triple therapy and adherence in COPD": [
                    ("Single-inhaler triple therapy reduces the number of devices a patient has to manage.",
                     pm("single inhaler triple therapy COPD adherence"), None),
                ],
                "COPD global burden WHO": [
                    ("WHO lists COPD as the fourth leading cause of death worldwide, with 3.5 million deaths in 2021.",
                     WHO, pm("COPD global burden deaths 2021")),
                ],
                "COPD prevalence and adherence data in Greece": FAIL,
            },
            {
                "Interventions that improve inhaler technique in elderly COPD patients": [
                    ("Hands-on training with teach-back improves inhaler technique, but errors return over time "
                     "without repeat checks.", pm("teach-back inhaler technique COPD"),
                     pm("inhaler technique training decline over time")),
                ],
                "Pharmacist-led inhaler education outcomes in COPD": [
                    ("Pharmacist-led inhaler education has improved technique and adherence in COPD studies.",
                     pm("pharmacist inhaler education COPD"), None),
                ],
                "Measuring peak inspiratory flow in COPD clinics": [
                    ("Peak inspiratory flow can be measured in clinic with a low-cost handheld meter set to the "
                     "resistance of the patient's device.", pm("In-Check DIAL peak inspiratory flow COPD"), None),
                ],
                "Electronic inhaler monitoring and COPD adherence": [
                    ("Electronic inhaler monitors can log use and send reminders; trials show better adherence, with "
                     "less consistent effects on exacerbations.", pm("electronic inhaler monitoring COPD adherence trial"),
                     None),
                ],
            },
            {
                "Mixing inhaler device types and errors in COPD": [
                    ("Using several device types that need different techniques is linked to more inhaler errors.",
                     pm("multiple inhaler devices errors COPD"), pm("mixed inhaler devices COPD outcomes")),
                ],
                "Cognitive and physical barriers to inhaler use in older adults": [
                    ("Cognitive impairment, arthritis and weak hand strength can all limit correct inhaler use in "
                     "older adults.", pm("cognitive impairment inhaler use elderly"),
                     pm("hand strength arthritis inhaler use older adults")),
                ],
                "Switching inhalers without consultation in COPD": [
                    ("Switching a patient's inhaler without a consultation and training has been linked to worse "
                     "disease control.", pm("non-consented inhaler switch outcomes"), None),
                ],
                "Soft mist and metered-dose inhalers for low inspiratory flow": [
                    ("Soft mist inhalers, and metered-dose inhalers used with a spacer, depend less on inspiratory "
                     "effort than dry powder inhalers.", pm("soft mist inhaler low inspiratory flow COPD"), None),
                ],
            },
        ],
        bottom_draft="Inhaler technique and adherence problems are common in older COPD patients and affect outcomes.",
        bottom="Many older COPD patients lose benefit through inhaler technique and adherence, not drug choice. GOLD "
               "asks clinicians to check both before escalating, so lead with device handling.",
        risks=["Evidence that single-inhaler triple therapy improves adherence is mixed.",
               "Adherence figures vary widely with study design and how adherence is measured.",
               "No Greece-specific prevalence or adherence data came back in this run."],
        talking=["Which inhaler errors does your clinic see most in patients over 70?",
                 "Do you check peak inspiratory flow before prescribing a dry powder inhaler?",
                 "How often is technique re-checked after the first training?"],
    ),
]

FACTS = {q: fs for s in SCENARIOS for r in s.rounds for q, fs in r.items()}
CONFIRM = {f[0]: f[2] for fs in FACTS.values() if fs for f in fs}


def match(task):
    t = (task or "").lower()
    return next((s for s in SCENARIOS if all(k in t for k in s.keys)), None)


async def subagent(q):
    if FACTS[q] is FAIL:
        await wait("fail")
        raise RuntimeError("simulated 429")
    await wait("subagent")
    return [{"fact": text, "url": url} for text, url, _ in FACTS[q]]


async def verify(fact):
    await wait("verify")
    url = CONFIRM[fact["fact"]]
    return {"verified": bool(url), "url": url}


async def phone(md, stats):
    """Sends to Telegram when it is configured; otherwise reports not sent, so the UI never claims a delivery."""
    from . import tools  # loads .env
    from .agents import phone_text
    if not (os.getenv("TELEGRAM_BOT_TOKEN") and os.getenv("TELEGRAM_CHAT_ID")):
        return False
    return await tools.telegram(phone_text(md, stats))
