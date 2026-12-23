"""Stage 3: Learning Profile Analysis (Strengths, Gaps, Readiness & Badge Proximity)."""

from __future__ import annotations

from typing import Dict, List, Tuple

from models import (
    BadgeOpportunity,
    LearningProfileAnalysis,
    StudentLearningProfile,
    SubjectLearningStat,
)

STYLE_TO_QUESTION_TYPES: Dict[str, List[str]] = {
    "VISUAL": ["HOTSPOT", "MATCHING", "SORTING", "MCQ"],
    "INTERACTIVE": ["DRAG_DROP", "SORTING", "MATCHING", "POLL"],
    "STEP_BY_STEP": ["TRUE_FALSE", "FILL_BLANK", "MCQ", "SHORT_ANSWER"],
    "PRACTICE_FIRST": ["MCQ", "TRUE_FALSE", "FILL_BLANK", "SHORT_ANSWER"],
    "ANALYTICAL": ["PROBLEM_SOLVING", "APPLICATION_BASED", "SHORT_ANSWER", "SORTING"],
}


def _classify_performance_tier(profile: StudentLearningProfile) -> str:
    total_acts = profile.mapActivitiesDone + profile.practiceActivitiesDone
    avg = profile.averageScore
    if total_acts == 0 and avg == 0:
        return "STARTER"
    if avg >= 85 and profile.mapActivitiesDone >= 2:
        return "ADVANCED"
    if avg >= 65:
        return "PROFICIENT"
    return "DEVELOPING"


def _determine_recommended_difficulty(profile: StudentLearningProfile) -> str:
    avg = profile.averageScore
    total_acts = profile.mapActivitiesDone + profile.practiceActivitiesDone
    if profile.difficultyPreference in {"EASY", "MEDIUM", "HARD"}:
        if profile.difficultyPreference == "HARD" and 0 < avg < 50:
            return "MEDIUM"
        return profile.difficultyPreference
    if total_acts == 0:
        return "EASY"
    if avg >= 80:
        return "HARD"
    if avg >= 55:
        return "MEDIUM"
    return "EASY"


def _classify_subjects(
    subject_stats: Dict[str, SubjectLearningStat],
) -> Tuple[List[str], List[str], List[str]]:
    strong: List[str] = []
    weak: List[str] = []
    untouched: List[str] = []

    for subj in sorted(subject_stats.keys()):
        if subj == "General":
            continue
        stat = subject_stats[subj]
        if stat.attemptCount == 0 and stat.masteryPercentage == 0:
            untouched.append(subj)
        elif (stat.attemptCount > 0 and stat.averageScore < 60.0) or stat.trend == "NEEDS_ATTENTION":
            weak.append(subj)
        elif stat.averageScore >= 75.0 or stat.masteryPercentage >= 70.0:
            strong.append(subj)

    return strong, weak, untouched


def _select_preferred_question_types(
    learning_style: str,
    question_type_stats: Dict[str, Dict[str, object]],
) -> List[str]:
    selected = list(STYLE_TO_QUESTION_TYPES.get(learning_style, STYLE_TO_QUESTION_TYPES["INTERACTIVE"]))
    weak_formats = sorted(
        (
            (qtype, float(qmeta.get("averageScore", 100.0)))  # type: ignore[arg-type]
            for qtype, qmeta in question_type_stats.items()
            if float(qmeta.get("averageScore", 100.0)) < 60.0  # type: ignore[arg-type]
        ),
        key=lambda item: item[1],
    )
    for qtype, _ in reversed(weak_formats):
        if qtype not in selected:
            selected.insert(0, qtype)
    return selected[:4]


ACTIVITY_MAP_STAGE_BADGES = [
    ("stage_ocean_explorer", "Ocean Explorer", "twemoji:compass", "Complete Stage 1 – Start Stage (40%+)", 1, 0.96),
    ("stage_coral_explorer", "Coral Explorer", "twemoji:coral", "Complete Stage 2 – Easy Stage (40%+)", 2, 0.90),
    ("stage_pearl_guardian", "Pearl Guardian", "twemoji:oyster", "Complete Stage 3 – Medium Stage (40%+)", 3, 0.84),
    ("stage_deep_sea_master", "Deep Sea Master", "twemoji:whale", "Complete Stage 4 – Hard Stage (40%+)", 4, 0.78),
    ("stage_ocean_champion", "Ocean Champion", "twemoji:trident-emblem", "Complete Stage 5 – Final Stage (40%+)", 5, 0.72),
]


def _compute_badge_opportunities(profile: StudentLearningProfile) -> List[BadgeOpportunity]:
    earned = set(profile.earnedBadges)
    opportunities: List[BadgeOpportunity] = []
    next_assigned = False

    for badge_id, badge_name, icon, requirement, stage_num, base_urgency in ACTIVITY_MAP_STAGE_BADGES:
        if badge_id in earned:
            continue
        urgency = round(min(0.99, base_urgency + (0.03 if not next_assigned else 0.0)), 2)
        next_assigned = True
        completed_for_stage = min(profile.mapActivitiesDone, stage_num)
        progress_text = (
            f"Next Activity Map milestone ({completed_for_stage}/{stage_num} stages)"
            if urgency >= 0.90 or stage_num <= profile.mapActivitiesDone + 1
            else f"Stage {stage_num} of 5 • Pass with 40%+"
        )
        opportunities.append(
            BadgeOpportunity(
                badgeId=badge_id,
                badgeName=badge_name,
                icon=icon,
                requirement=requirement,
                progressText=progress_text,
                urgency=urgency,
            )
        )

    opportunities.sort(key=lambda b: b.urgency, reverse=True)
    return opportunities[:4]


def _build_notes_and_headline(
    profile: StudentLearningProfile,
    rec_diff: str,
    strong: List[str],
    weak: List[str],
    untouched: List[str],
    opportunities: List[BadgeOpportunity],
) -> Tuple[str, List[str]]:
    notes: List[str] = []
    if weak:
        notes.append(f"Focus needed in {', '.join(weak)} to lift scores above 60%.")
    if profile.lowScoreActivityIds:
        notes.append(
            f"{len(profile.lowScoreActivityIds)} Activity Map exercise(s) scored below 60% and are great candidates for a higher-score retry."
        )
    if strong:
        notes.append(f"Strong mastery in {', '.join(strong)} — ready for {rec_diff.lower()} challenges.")
    if untouched:
        notes.append(f"New subjects ready to explore: {', '.join(untouched)}.")
    if opportunities:
        top_b = opportunities[0]
        notes.append(f"Next batch goal: {top_b.badgeName} ({top_b.progressText}).")

    style_label = profile.learningStyle.lower().replace("_", " ")
    if weak:
        headline = (
            f"Boost your skills in {weak[0]} with {rec_diff.lower()}-level quests "
            f"tailored to your {style_label} style."
        )
    elif strong:
        headline = (
            f"Awesome momentum in {', '.join(strong)}! Step up to {rec_diff.lower()} "
            "challenges and unlock your next batch."
        )
    else:
        headline = (
            f"Ready to explore {profile.gradeLevel}! Start with {rec_diff.lower()} "
            f"quests picked for your {style_label} style."
        )

    return headline, notes


class LearningProfileAnalyzer:
    """Analyzes a StudentLearningProfile to identify gaps, difficulty fit, and next badges."""

    def analyze(self, profile: StudentLearningProfile) -> LearningProfileAnalysis:
        tier = _classify_performance_tier(profile)
        rec_diff = _determine_recommended_difficulty(profile)
        strong, weak, untouched = _classify_subjects(profile.subjectStats)
        preferred_qtypes = _select_preferred_question_types(
            profile.learningStyle,
            profile.questionTypeStats,
        )
        opportunities = _compute_badge_opportunities(profile)
        headline, notes = _build_notes_and_headline(
            profile=profile,
            rec_diff=rec_diff,
            strong=strong,
            weak=weak,
            untouched=untouched,
            opportunities=opportunities,
        )

        return LearningProfileAnalysis(
            performanceTier=tier,  # type: ignore[arg-type]
            recommendedDifficulty=rec_diff,  # type: ignore[arg-type]
            strongSubjects=strong,
            weakSubjects=weak,
            untouchedSubjects=untouched,
            preferredQuestionTypes=preferred_qtypes,
            badgeOpportunities=opportunities,
            insightHeadline=headline,
            analysisNotes=notes,
        )
