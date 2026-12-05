"""Reviewed passages for justifying training adaptations."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RevisionPassage:
    id: str
    title: str
    section: str
    url: str
    summary: str
    scope: str


PASSAGES = (
    RevisionPassage(
        "nhs-c25k-repeat", "NHS · Couch to 5K", "Semaine 5",
        "https://www.nhs.uk/better-health/get-active/get-running-with-couch-to-5k/couch-to-5k-running-plan/",
        "Le programme débutant encourage une progression par étapes et permet de répéter des sorties ou des semaines quand c’est nécessaire.",
        "beginner",
    ),
    RevisionPassage(
        "higdon-half-flexibility", "Hal Higdon · Semi-marathon Novice 2", "Long runs",
        "https://www.halhigdon.com/training-programs/half-marathon-training/novice-2-half-marathon/",
        "Ce plan pour coureurs déjà actifs permet de décaler une séance ou d’en manquer une occasionnellement. "
        "Il donne une place importante à la progression des sorties longues.",
        "half",
    ),
    RevisionPassage(
        "higdon-marathon-flexibility", "Hal Higdon · Marathon Intermediate 1", "Long Runs",
        "https://www.halhigdon.com/training-programs/marathon-training/intermediate-1-marathon/",
        "Ce plan marathon privilégie la régularité et permet de manquer une séance occasionnelle ou d’ajuster le calendrier. "
        "L’auteur insiste sur le rôle des sorties longues.",
        "marathon",
    ),
)


def find_revision_passages(level, distance, outcomes):
    if not {"manquée", "écourtée"}.intersection(outcomes):
        return ()
    scope = "beginner" if level == "beginner" else distance
    return tuple(passage for passage in PASSAGES if passage.scope == scope)


def cited_passages(passages, identifiers):
    return tuple(passage for passage in passages if passage.id in identifiers)
