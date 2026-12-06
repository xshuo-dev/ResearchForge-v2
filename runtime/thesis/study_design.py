# RC15 StudyDesign/Hypothesis/ExperimentDesign ResearchGap entity service.
# Pure storage - no LLM calls, never fabricates research design.
from __future__ import annotations
import json
import uuid
from dataclasses import dataclass, field
from typing import Any
from datetime import datetime, timezone

RC15_VERDICTS = frozenset({'proposed', 'supported', 'refuted', 'inconclusive'})

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()

def _new_id(prefix: str, *parts: str) -> str:
    slug = '_'.join(str(p) for p in parts if p)[:60] or ''
    return prefix + '_' + slug[:30] + '_' + uuid.uuid4().hex[:8]


class StudyDesignError(ValueError):
    pass

class DuplicateEntityError(StudyDesignError):
    pass

class NotFoundError(StudyDesignError):
    pass

@dataclass
class StudyDesign:
    design_id: str
    project_id: str
    title: str = ''
    kind: str = 'observational'
    question_ids: list[str] = field(default_factory=list)
    variables: dict[str, Any] = field(default_factory=dict)
    sample_size: str = ''
    inclusion_criteria: list[str] = field(default_factory=list)
    exclusion_criteria: list[str] = field(default_factory=list)
    created_at: str = ''
    created_by: str = ''

    def describe(self) -> dict[str, Any]:
        return {
            'design_id': self.design_id, 'project_id': self.project_id,
            'title': self.title, 'kind': self.kind,
            'question_ids': self.question_ids, 'variables': self.variables,
            'sample_size': self.sample_size,
            'inclusion_criteria': self.inclusion_criteria,
            'exclusion_criteria': self.exclusion_criteria,
            'created_at': self.created_at, 'created_by': self.created_by,
        }

@dataclass
class Hypothesis:
    hypothesis_id: str
    project_id: str
    statement: str = ''
    direction: str = 'positive'
    type: str = 'research_hypothesis'
    status: str = 'proposed'
    confidence: float = 0.0
    supporting_evidence: list[str] = field(default_factory=list)
    design_id: str = ''
    created_at: str = ''
    created_by: str = ''

    def describe(self) -> dict[str, Any]:
        return {
            'hypothesis_id': self.hypothesis_id, 'project_id': self.project_id,
            'statement': self.statement, 'direction': self.direction,
            'type': self.type, 'status': self.status, 'confidence': self.confidence,
            'supporting_evidence': self.supporting_evidence, 'design_id': self.design_id,
            'created_at': self.created_at, 'created_by': self.created_by,
        }

@dataclass
class ExperimentDesign:
    experiment_id: str
    project_id: str
    hypothesis_id: str = ''
    design_type: str = 'none'
    treatment_groups: list[str] = field(default_factory=list)
    control_group: str = ''
    outcome_measures: list[str] = field(default_factory=list)
    randomization: str = ''
    blinding: str = ''
    power: str = ''
    protocol: str = ''
    created_at: str = ''
    created_by: str = ''

    def describe(self) -> dict[str, Any]:
        return {
            'experiment_id': self.experiment_id, 'project_id': self.project_id,
            'hypothesis_id': self.hypothesis_id, 'design_type': self.design_type,
            'treatment_groups': self.treatment_groups, 'control_group': self.control_group,
            'outcome_measures': self.outcome_measures, 'randomization': self.randomization,
            'blinding': self.blinding, 'power': self.power, 'protocol': self.protocol,
            'created_at': self.created_at, 'created_by': self.created_by,
        }

@dataclass
class ResearchGap:
    gap_id: str
    project_id: str
    domain: str = ''
    description: str = ''
    evidence_covered: list[str] = field(default_factory=list)
    evidence_missing: list[str] = field(default_factory=list)
    severity: str = 'medium'
    status: str = 'open'
    created_at: str = ''
    created_by: str = ''

    def describe(self) -> dict[str, Any]:
        return {
            'gap_id': self.gap_id, 'project_id': self.project_id,
            'domain': self.domain, 'description': self.description,
            'evidence_covered': self.evidence_covered, 'evidence_missing': self.evidence_missing,
            'severity': self.severity, 'status': self.status,
            'created_at': self.created_at, 'created_by': self.created_by,
        }


class IntelligentDesignService:
    """Creates and manages study designs, hypotheses, experiment plans, and research gaps."""

    def __init__(self, store: Any):
        self.store = store

    # ---- Study Design ----
    def create_study_design(
        self, project_id: str, title: str, *, kind: str = 'observational',
        question_ids: list[str] | None = None, variables: dict | None = None,
        sample_size: str = '', inclusion_criteria: list[str] | None = None,
        exclusion_criteria: list[str] | None = None, created_by: str = '',
    ) -> StudyDesign:
        if not title.strip():
            raise StudyDesignError('a study design needs a title')
        store = self.store
        design_id = store.create_study_design(
            project_id, f'dsg_{uuid.uuid4().hex[:12]}',
            title=title.strip(), kind=kind, question_ids=question_ids,
            variables=variables, sample_size=sample_size,
            inclusion_criteria=inclusion_criteria,
            exclusion_criteria=exclusion_criteria, created_by=created_by,
        )
        d = StudyDesign(
            design_id=design_id['design_id'], project_id=project_id,
            title=title.strip(), kind=kind,
            question_ids=design_id.get('question_ids') or [],
            variables=design_id.get('variables') or {},
            sample_size=sample_size,
            inclusion_criteria=design_id.get('inclusion_criteria') or [],
            exclusion_criteria=design_id.get('exclusion_criteria') or [],
            created_at=design_id.get('created_at', ''), created_by=created_by,
        )
        return d

    def get_study_design(self, project_id: str, design_id: str) -> StudyDesign:
        row = self.store.get_study_design(project_id, design_id)
        return StudyDesign(**row)

    def list_study_designs(self, project_id: str) -> list[StudyDesign]:
        rows = self.store.list_study_designs(project_id)
        return [StudyDesign(**r) for r in rows]

    def link_question_to_design(self, project_id: str, design_id: str, claim_id: str) -> dict:
        """Link an existing Claim as a research question target to this design."""
        self.store.get_study_design(project_id, design_id)
        self.store.conn.execute(
            "UPDATE study_designs SET question_ids=json_insert(question_ids,'-1',?) "
            "WHERE design_id=? AND project_id=?",
            (claim_id, design_id, project_id),
        )
        self.store.conn.commit()
        return {'design_id': design_id, 'claim_id': claim_id, 'linked': True}

    # ---- Hypothesis ----
    def create_hypothesis(
        self, project_id: str, statement: str, *, direction: str = 'positive',
        type: str = 'research_hypothesis', status: str = 'proposed',
        confidence: float = 0.0, design_id: str = '',
        supporting_evidence: list[str] | None = None, created_by: str = '',
    ) -> Hypothesis:
        stmt = (statement or '').strip()
        if not stmt:
            raise StudyDesignError('a hypothesis needs a statement')
        hid = self.store.create_hypothesis(
            project_id, f'hyph_{uuid.uuid4().hex[:12]}',
            statement=stmt, direction=direction, type=type, status=status,
            confidence=confidence, design_id=design_id,
            supporting_evidence=supporting_evidence, created_by=created_by,
        )
        return Hypothesis(**hid)

    def get_hypothesis(self, project_id: str, hypothesis_id: str) -> Hypothesis:
        return Hypothesis(**self.store.get_hypothesis(project_id, hypothesis_id))

    def list_hypotheses(self, project_id: str, *, design_id: str | None = None) -> list[Hypothesis]:
        rows = self.store.list_hypotheses(project_id, design_id=design_id)
        return [Hypothesis(**r) for r in rows]

    def link_claim_to_hypothesis(self, project_id: str, hypothesis_id: str, claim_id: str) -> dict:
        """Add a Claim ID to the supporting evidence of a Hypothesis."""
        h = self.store.get_hypothesis(project_id, hypothesis_id)
        ev = h.get('supporting_evidence') or []
        if claim_id not in ev:
            ev.append(claim_id)
        self.store.link_hypothesis_to_claim(project_id, hypothesis_id, claim_id)
        return {'hypothesis_id': hypothesis_id, 'claim_id': claim_id, 'linked': True}

    def update_hypothesis_status(
        self, project_id: str, hypothesis_id: str, status: str
    ) -> Hypothesis:
        if status not in RC15_VERDICTS:
            raise StudyDesignError(f'invalid hypothesis status: {status}')
        h = self.store.get_hypothesis(project_id, hypothesis_id)
        new_ev = list(h.get('supporting_evidence') or [])
        self.store.conn.execute(
            "UPDATE hypotheses SET status=?, supporting_evidence=json_set(supporting_evidence) "
            "WHERE hypothesis_id=? AND project_id=?",
            (status, hypothesis_id, project_id),
        )
        self.store.conn.commit()
        return Hypothesis(**self.store.get_hypothesis(project_id, hypothesis_id))

    # ---- Experiment Design ----
    def create_experiment_design(
        self, project_id: str, *, hypothesis_id: str = '',
        design_type: str = 'none', treatment_groups: list[str] | None = None,
        control_group: str = '', outcome_measures: list[str] | None = None,
        randomization: str = '', blinding: str = '', power: str = '',
        protocol: str = '', created_by: str = '',
    ) -> ExperimentDesign:
        exp_id = self.store.create_experiment_design(
            project_id, f'exp_{uuid.uuid4().hex[:12]}',
            hypothesis_id=hypothesis_id, design_type=design_type,
            treatment_groups=treatment_groups, control_group=control_group,
            outcome_measures=outcome_measures, randomization=randomization,
            blinding=blinding, power=power, protocol=protocol,
            created_by=created_by,
        )
        return ExperimentDesign(**exp_id)

    def get_experiment_design(self, project_id: str, experiment_id: str) -> ExperimentDesign:
        return ExperimentDesign(**self.store.get_experiment_design(project_id, experiment_id))

    def list_experiment_designs(
        self, project_id: str, *, hypothesis_id: str | None = None
    ) -> list[ExperimentDesign]:
        rows = self.store.list_experiment_designs(project_id, hypothesis_id=hypothesis_id)
        return [ExperimentDesign(**r) for r in rows]

    # ---- Research Gap ----
    def create_research_gap(
        self, project_id: str, *, domain: str = '', description: str = '',
        evidence_covered: list[str] | None = None, evidence_missing: list[str] | None = None,
        severity: str = 'medium', status: str = 'open', created_by: str = '',
    ) -> ResearchGap:
        desc = (description or '').strip()
        if not desc:
            raise StudyDesignError('a research gap needs a description')
        g_id = self.store.create_research_gap(
            project_id, f'gap_{uuid.uuid4().hex[:12]}',
            domain=domain, description=desc,
            evidence_covered=evidence_covered, evidence_missing=evidence_missing,
            severity=severity, status=status, created_by=created_by,
        )
        return ResearchGap(**g_id)

    def get_research_gap(self, project_id: str, gap_id: str) -> ResearchGap:
        return ResearchGap(**self.store.get_research_gap(project_id, gap_id))

    def list_research_gaps(
        self, project_id: str, *, severity: str | None = None, status: str | None = None
    ) -> list[ResearchGap]:
        rows = self.store.list_research_gaps(project_id, severity=severity, status=status)
        return [ResearchGap(**r) for r in rows]

    # ---- Full Design View ----
    def get_research_design(self, project_id: str) -> dict[str, Any]:
        """Full RC15 research design: all entities scoped to one project."""
        studies = self.store.list_study_designs(project_id)
        hypotheses = self.store.list_hypotheses(project_id)
        experiments = self.store.list_experiment_designs(project_id)
        gaps = self.store.list_research_gaps(project_id)
        designs_with_hyphs = []
        for s in studies:
            hyphs = [h for h in hypotheses if h.get('design_id') == s['design_id']]
            designs_with_hyphs.append({**s, 'hypotheses': hyphs})
        return {
            'projectId': project_id,
            'studyDesigns': designs_with_hyphs,
            'hypotheses': hypotheses,
            'experimentDesigns': experiments,
            'researchGaps': gaps,
            'counts': {
                'studyDesigns': len(studies),
                'hypotheses': len(hypotheses),
                'experimentDesigns': len(experiments),
                'researchGaps': len(gaps),
            },
        }
