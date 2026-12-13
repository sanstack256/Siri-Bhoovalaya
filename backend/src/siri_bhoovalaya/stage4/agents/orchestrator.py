"""Stage 4 Research Workflow Orchestrator, Persisted State Machine, Budget & Permission Enforcer,
Human Decision Recorder, and Immutable 27-Section Research Report Generator.

Workflow State Machine (Section 17):
RECEIVED -> SOURCE_INSPECTED -> MATRIX_EXEMPLAR_RESOLVED -> POEM_CONTEXT_RESOLVED
-> DECODE_VALIDATED -> EVIDENCE_RETRIEVED -> HYPOTHESES_GENERATED -> CONSTRAINTS_CHECKED
-> ADVERSARIAL_VERIFICATION -> (ACCEPTED | REJECTED | NEEDS_MORE_EVIDENCE | ABSTAINED)
-> REPORT_PUBLISHED
"""

from datetime import datetime, timezone
import hashlib
import json
import time
import uuid
from sqlalchemy.orm import Session

from siri_bhoovalaya.config import get_settings
from siri_bhoovalaya.db.decode_models import BandhaVersion, DecodeRun, MappingVersion, Position
from siri_bhoovalaya.db.models import Matrix, MatrixVersion
from siri_bhoovalaya.db.stage4_models import (
    AgentExecutionEvent,
    AgentTask,
    AgentToolCall,
    ConstraintResult,
    EvidencePack,
    EvidencePackItem,
    Hypothesis,
    HypothesisEvidenceLink,
    MatrixAnnotation,
    MatrixExemplar,
    PoemDocument,
    PoemVerse,
    ReferenceDocument,
    ResearchDecision,
    ResearchReport,
    ResearchWorkflow,
    VerificationFinding,
    VerificationRun,
)
from siri_bhoovalaya.graph.repository import enqueue_graph_projection
from siri_bhoovalaya.stage4.agents.adversarial_verifier import run_adversarial_verification
from siri_bhoovalaya.stage4.agents.constraint_solver import evaluate_hard_constraints
from siri_bhoovalaya.stage4.agents.contracts import (
    AGENT_TOOL_PERMISSIONS,
    WorkflowBudgetConfig,
)
from siri_bhoovalaya.stage4.agents.specialists import (
    run_historical_research_agent,
    run_hypothesis_agent,
    run_pdf_matrix_reference_agent,
    run_poem_kannada_text_agent,
    run_script_glyph_agent,
)
from siri_bhoovalaya.storage.minio_adapter import get_storage


def _sha256_canonical(obj: object) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


class BudgetExceededError(RuntimeError):
    pass


class PermissionDeniedToolError(PermissionError):
    pass


class ResearchWorkflowOrchestrator:
    """Persisted state-machine orchestrator enforcing budgets, tool permissions,
    typed schema validation, deterministic constraints, adversarial verification,
    and immutable 27-section report generation.
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    def _transition(
        self,
        wf: ResearchWorkflow,
        to_state: str,
        actor: str,
        reason: str,
        *,
        task_id: str | None = None,
        output_ref: str | None = None,
    ) -> None:
        from_state = wf.state
        now = datetime.now(timezone.utc)
        wf.state = to_state
        wf.updated_at = now
        hist = list(wf.state_history_json or [])
        hist.append(
            {
                "from_state": from_state,
                "to_state": to_state,
                "actor": actor,
                "reason": reason,
                "output_ref": output_ref,
                "timestamp": now.isoformat(),
            }
        )
        wf.state_history_json = hist
        self.db.add(
            AgentExecutionEvent(
                id=str(uuid.uuid4()),
                workflow_id=wf.id,
                agent_task_id=task_id,
                from_state=from_state,
                to_state=to_state,
                actor=actor,
                reason=reason,
                input_manifest_json=wf.input_manifest_json or {},
                output_ref=output_ref,
            )
        )
        self.db.flush()

    def _make_tool_executor(
        self,
        wf: ResearchWorkflow,
        budget: WorkflowBudgetConfig,
        task_id_holder: list[str | None],
        t_start: float,
    ):
        def execute_tool(agent_name: str, tool_name: str, args: dict, fn):
            usage = dict(wf.budget_usage_json or {"agent_calls": 0, "tool_calls": 0, "tokens_used": 0})
            elapsed = time.perf_counter() - t_start
            if elapsed > budget.max_workflow_duration_seconds:
                raise BudgetExceededError(f"Workflow duration budget ({budget.max_workflow_duration_seconds}s) exceeded.")
            if usage["tool_calls"] >= budget.max_tool_calls:
                raise BudgetExceededError(f"Tool call budget ({budget.max_tool_calls}) exceeded.")

            allowed = tool_name in AGENT_TOOL_PERMISSIONS.get(agent_name, set())
            t0 = time.perf_counter()
            if not allowed:
                self.db.add(
                    AgentToolCall(
                        id=str(uuid.uuid4()),
                        workflow_id=wf.id,
                        agent_task_id=task_id_holder[0],
                        agent_name=agent_name,
                        tool_name=tool_name,
                        arguments_json=args,
                        result_summary_json={"error": "permission_denied"},
                        allowed=False,
                        duration_ms=0.0,
                    )
                )
                self.db.commit()
                raise PermissionDeniedToolError(f"Agent '{agent_name}' is not permitted to invoke tool '{tool_name}'.")

            result = fn()
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            usage["tool_calls"] = usage.get("tool_calls", 0) + 1
            wf.budget_usage_json = usage
            self.db.add(
                AgentToolCall(
                    id=str(uuid.uuid4()),
                    workflow_id=wf.id,
                    agent_task_id=task_id_holder[0],
                    agent_name=agent_name,
                    tool_name=tool_name,
                    arguments_json=args,
                    result_summary_json={"type": type(result).__name__},
                    allowed=True,
                    duration_ms=dur_ms,
                )
            )
            self.db.flush()
            return result

        return execute_tool

    def _run_agent_task(
        self,
        wf: ResearchWorkflow,
        budget: WorkflowBudgetConfig,
        agent_name: str,
        task_type: str,
        input_payload: dict,
        task_id_holder: list[str | None],
        fn,
    ):
        usage = dict(wf.budget_usage_json or {"agent_calls": 0, "tool_calls": 0, "tokens_used": 0})
        if usage["agent_calls"] >= budget.max_agent_calls:
            raise BudgetExceededError(f"Agent call budget ({budget.max_agent_calls}) exceeded.")

        task = AgentTask(
            id=str(uuid.uuid4()),
            workflow_id=wf.id,
            agent_name=agent_name,
            task_type=task_type,
            status="RUNNING",
            input_json=input_payload,
        )
        self.db.add(task)
        self.db.flush()
        task_id_holder[0] = task.id
        t0 = time.perf_counter()
        before_tools = usage.get("tool_calls", 0)
        try:
            res = fn()
            dur_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            # Extract Pydantic validated dict if applicable
            if hasattr(res, "model_dump"):
                out_dict = res.model_dump()
                schema_ok = True
            elif isinstance(res, tuple) and hasattr(res[0], "model_dump"):
                out_dict = res[0].model_dump()
                schema_ok = True
            else:
                out_dict = res if isinstance(res, dict) else {"result": str(res)}
                schema_ok = True

            task.status = "COMPLETED"
            task.output_json = out_dict
            task.schema_valid = schema_ok
            task.duration_ms = dur_ms
            task.tool_calls_count = (wf.budget_usage_json or {}).get("tool_calls", 0) - before_tools
            task.completed_at = datetime.now(timezone.utc)
            usage = dict(wf.budget_usage_json or {})
            usage["agent_calls"] = usage.get("agent_calls", 0) + 1
            wf.budget_usage_json = usage
            self.db.flush()
            return res, task
        except Exception as exc:
            task.status = "FAILED"
            task.error_message = str(exc)
            task.duration_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            task.completed_at = datetime.now(timezone.utc)
            self.db.commit()
            raise

    def create_and_run_workflow(
        self,
        *,
        research_question: str,
        reference_document_id: str | None = None,
        matrix_exemplar_id: str | None = None,
        decode_run_id: str | None = None,
        poem_document_id: str | None = None,
        candidate_query_override: str | None = None,
        created_by: str = "researcher",
        budget_config: dict | None = None,
        include_synthetic_poems: bool = False,
        flag_post_hoc_revision: bool = False,
        extra_assumptions: list[str] | None = None,
    ) -> ResearchWorkflow:
        """Create a persisted ResearchWorkflow and execute the full bounded Stage 4 pipeline
        through Adversarial Verification and initial Report Publication.
        """
        t_start = time.perf_counter()
        budget = WorkflowBudgetConfig(**(budget_config or {}))

        # Resolve linked records
        ref_doc = (
            self.db.query(ReferenceDocument).filter(ReferenceDocument.id == reference_document_id).first()
            if reference_document_id
            else self.db.query(ReferenceDocument).order_by(ReferenceDocument.created_at.desc()).first()
        )
        exemplar = (
            self.db.query(MatrixExemplar).filter(MatrixExemplar.id == matrix_exemplar_id).first()
            if matrix_exemplar_id
            else None
        )
        if exemplar and not ref_doc:
            ref_doc = self.db.query(ReferenceDocument).filter(ReferenceDocument.id == exemplar.reference_document_id).first()
        decode_run = (
            self.db.query(DecodeRun).filter(DecodeRun.id == decode_run_id).first()
            if decode_run_id
            else None
        )
        poem_doc = (
            self.db.query(PoemDocument).filter(PoemDocument.id == poem_document_id).first()
            if poem_document_id
            else (
                self.db.query(PoemDocument)
                .filter(PoemDocument.reference_document_id == ref_doc.id)
                .first()
                if ref_doc
                else None
            )
        )

        input_manifest = {
            "research_question": research_question,
            "reference_document_id": ref_doc.id if ref_doc else None,
            "reference_pdf_sha256": ref_doc.sha256 if ref_doc else None,
            "matrix_exemplar_id": exemplar.id if exemplar else None,
            "decode_run_id": decode_run.id if decode_run else None,
            "decode_run_integrity_hash": decode_run.integrity_hash if decode_run else None,
            "matrix_version_id": decode_run.matrix_version_id if decode_run else None,
            "poem_document_id": poem_doc.id if poem_doc else None,
            "candidate_query_override": candidate_query_override,
            "include_synthetic_poems": include_synthetic_poems,
        }

        wf = ResearchWorkflow(
            id=str(uuid.uuid4()),
            research_question=research_question,
            reference_document_id=ref_doc.id if ref_doc else None,
            matrix_exemplar_id=exemplar.id if exemplar else None,
            matrix_version_id=decode_run.matrix_version_id if decode_run else None,
            decode_run_id=decode_run.id if decode_run else None,
            poem_document_id=poem_doc.id if poem_doc else None,
            state="RECEIVED",
            budget_config_json=budget.model_dump(),
            budget_usage_json={"agent_calls": 0, "tool_calls": 0, "tokens_used": 0},
            input_manifest_json=input_manifest,
            state_history_json=[],
            created_by=created_by,
        )
        self.db.add(wf)
        self.db.flush()
        self._transition(wf, "RECEIVED", "orchestrator", "Workflow initialized and input manifest persisted.")

        task_id_holder: list[str | None] = [None]
        exec_tool = self._make_tool_executor(wf, budget, task_id_holder, t_start)

        # 1. SOURCE_INSPECTED & MATRIX_EXEMPLAR_RESOLVED — PDF and Matrix Reference Agent
        pdf_out, t_pdf = self._run_agent_task(
            wf,
            budget,
            "pdf_matrix_reference_agent",
            "inspect_pdf_and_matrix_exemplar",
            {"reference_document_id": ref_doc.id if ref_doc else None, "exemplar_id": exemplar.id if exemplar else None},
            task_id_holder,
            lambda: run_pdf_matrix_reference_agent(
                self.db, execute_tool=exec_tool, reference_document=ref_doc, matrix_exemplar=exemplar
            ),
        )
        self._transition(wf, "SOURCE_INSPECTED", "pdf_matrix_reference_agent", "Reference PDF inspected.", task_id=t_pdf.id)
        self._transition(
            wf,
            "MATRIX_EXEMPLAR_RESOLVED",
            "pdf_matrix_reference_agent",
            f"Matrix exemplar resolved (layout={pdf_out.layout_classification}).",
            task_id=t_pdf.id,
            output_ref=exemplar.id if exemplar else None,
        )

        # 2. POEM_CONTEXT_RESOLVED — Poem and Kannada Text Agent
        query_str = candidate_query_override or (decode_run.output_text if decode_run else "") or ""
        poem_out, t_poem = self._run_agent_task(
            wf,
            budget,
            "poem_kannada_text_agent",
            "search_and_compare_poem_corpus",
            {"poem_document_id": poem_doc.id if poem_doc else None, "query": query_str},
            task_id_holder,
            lambda: run_poem_kannada_text_agent(
                self.db,
                execute_tool=exec_tool,
                poem_document=poem_doc,
                candidate_query=query_str,
                include_synthetic=include_synthetic_poems,
            ),
        )
        self._transition(
            wf,
            "POEM_CONTEXT_RESOLVED",
            "poem_kannada_text_agent",
            f"Poem corpus searched ({poem_out.total_verses_in_corpus} verses; exact={len(poem_out.exact_matches)}, near/partial={len(poem_out.near_and_partial_matches)}).",
            task_id=t_poem.id,
            output_ref=poem_doc.id if poem_doc else None,
        )

        # 3. DECODE_VALIDATED — Pre-check Stage 3 decode manifest + Script Agent
        script_out, t_script = self._run_agent_task(
            wf,
            budget,
            "script_glyph_agent",
            "analyze_script_and_glyphs",
            {"candidate_text": query_str[:200]},
            task_id_holder,
            lambda: run_script_glyph_agent(self.db, execute_tool=exec_tool, candidate_text=query_str),
        )
        self._transition(
            wf,
            "DECODE_VALIDATED",
            "orchestrator",
            (
                f"Stage 3 DecodeRun {decode_run.id} manifest loaded (status={decode_run.output_status})."
                if decode_run
                else "No Stage 3 DecodeRun supplied; deterministic constraint solver will flag missing decode."
            ),
            task_id=t_script.id,
            output_ref=decode_run.id if decode_run else None,
        )

        # 4. EVIDENCE_RETRIEVED — Historical Research Agent + Evidence Pack
        (res_out, ev_pack, ev_items), t_res = self._run_agent_task(
            wf,
            budget,
            "historical_research_agent",
            "retrieve_historical_and_counter_evidence",
            {"query_text": query_str, "max_items": budget.max_retrieval_results},
            task_id_holder,
            lambda: run_historical_research_agent(
                self.db,
                execute_tool=exec_tool,
                workflow_id=wf.id,
                query_text=query_str,
                matrix_exemplar_id=exemplar.id if exemplar else None,
                poem_document_id=poem_doc.id if poem_doc else None,
                max_items=budget.max_retrieval_results,
                include_synthetic_poems=include_synthetic_poems,
            ),
        )
        self._transition(
            wf,
            "EVIDENCE_RETRIEVED",
            "historical_research_agent",
            f"EvidencePack v{ev_pack.version} built ({res_out.total_items} items, {res_out.contradicting_count} contradicting, {res_out.negative_search_count} negative searches).",
            task_id=t_res.id,
            output_ref=ev_pack.id,
        )

        # 5. HYPOTHESES_GENERATED — Hypothesis Agent
        hyp_out, t_hyp = self._run_agent_task(
            wf,
            budget,
            "hypothesis_agent",
            "generate_competing_hypotheses",
            {"max_hypotheses": budget.max_hypotheses},
            task_id_holder,
            lambda: run_hypothesis_agent(
                execute_tool=exec_tool,
                decode_run=decode_run,
                pdf_out=pdf_out,
                poem_out=poem_out,
                script_out=script_out,
                evidence_items=ev_items,
                max_hypotheses=budget.max_hypotheses,
            ),
        )

        pos = (
            self.db.query(Position).filter(Position.id == decode_run.position_id).first()
            if decode_run
            else None
        )
        persisted_hyps: list[Hypothesis] = []
        for prop in hyp_out.proposals:
            merged_assumptions = list(prop.assumptions) + list(extra_assumptions or [])
            h = Hypothesis(
                id=str(uuid.uuid4()),
                workflow_id=wf.id,
                rank_order=prop.rank_order,
                decode_run_id=decode_run.id if decode_run else None,
                pdf_page_index=exemplar.pdf_page_index if exemplar else None,
                matrix_exemplar_id=exemplar.id if exemplar else None,
                matrix_version_id=decode_run.matrix_version_id if decode_run else None,
                starting_position_json=(
                    {"position_id": pos.id, "row": pos.row_no, "col": pos.col_no, "coordinate_system": pos.coordinate_system}
                    if pos
                    else None
                ),
                bandha_version_id=decode_run.bandha_version_id if decode_run else None,
                traversal_params_json=(decode_run.input_manifest_json or {}).get("params") if decode_run else None,
                mapping_version_id=decode_run.mapping_version_id if decode_run else None,
                composition_rule_version_id=decode_run.composition_rule_version_id if decode_run else None,
                candidate_text=prop.candidate_text,
                candidate_language_variety=prop.candidate_language_variety,
                candidate_script=prop.candidate_script,
                relevant_poem_verses_json=prop.relevant_poem_verses,
                poem_match_type=prop.poem_match_type,
                assumptions_json=merged_assumptions,
                unresolved_questions_json=prop.unresolved_questions,
                hard_constraints_passed=False,
                soft_evidence_scores_json=prop.soft_evidence_scores,
                status="PROPOSED",
                is_post_hoc_revision=bool(flag_post_hoc_revision or prop.is_post_hoc_revision),
                created_by_agent="hypothesis_agent",
            )
            self.db.add(h)
            self.db.flush()
            for eid in prop.supporting_evidence_item_ids:
                self.db.add(
                    HypothesisEvidenceLink(
                        id=str(uuid.uuid4()),
                        hypothesis_id=h.id,
                        evidence_pack_item_id=eid,
                        relation="SUPPORTS",
                        explanation="Linked by HypothesisAgent from versioned EvidencePack.",
                    )
                )
            for eid in prop.contradicting_evidence_item_ids:
                self.db.add(
                    HypothesisEvidenceLink(
                        id=str(uuid.uuid4()),
                        hypothesis_id=h.id,
                        evidence_pack_item_id=eid,
                        relation="CONTRADICTS",
                        explanation="Counter-evidence retained by HypothesisAgent.",
                    )
                )
            persisted_hyps.append(h)

        self.db.commit()
        self._transition(
            wf,
            "HYPOTHESES_GENERATED",
            "hypothesis_agent",
            f"Generated {len(persisted_hyps)} competing hypothesis candidate(s).",
            task_id=t_hyp.id,
        )

        # 6. CONSTRAINTS_CHECKED — Deterministic Constraint Solver
        constraints_by_hyp: dict[str, list[ConstraintResult]] = {}
        _, t_cs = self._run_agent_task(
            wf,
            budget,
            "deterministic_constraint_solver",
            "evaluate_hard_constraints",
            {"hypothesis_count": len(persisted_hyps)},
            task_id_holder,
            lambda: {
                "results": [
                    {
                        "hypothesis_id": h.id,
                        "passed": evaluate_hard_constraints(
                            self.db,
                            workflow_id=wf.id,
                            hypothesis=h,
                            decode_run=decode_run,
                            matrix_exemplar=exemplar,
                            reference_document=ref_doc,
                        )[0],
                    }
                    for h in persisted_hyps
                ]
            },
        )
        for h in persisted_hyps:
            constraints_by_hyp[h.id] = (
                self.db.query(ConstraintResult)
                .filter(ConstraintResult.workflow_id == wf.id, ConstraintResult.hypothesis_id == h.id)
                .all()
            )
        any_hard_passed = any(h.hard_constraints_passed for h in persisted_hyps)
        self._transition(
            wf,
            "CONSTRAINTS_CHECKED",
            "deterministic_constraint_solver",
            f"Deterministic hard constraints checked (any_hypothesis_passed={any_hard_passed}).",
            task_id=t_cs.id,
        )

        # 7. ADVERSARIAL_VERIFICATION — Adversarial Verifier
        vruns = self.run_verification_stage(
            wf,
            persisted_hyps=persisted_hyps,
            constraints_by_hyp=constraints_by_hyp,
            ev_pack=ev_pack,
            ev_items=ev_items,
            decode_run=decode_run,
            exemplar=exemplar,
            budget=budget,
            task_id_holder=task_id_holder,
        )

        # Enqueue FalkorDB Stage 4 Hypothesis projections via durable outbox
        ev_by_id = {e.id: e for e in ev_items}
        for h in persisted_hyps:
            links = self.db.query(HypothesisEvidenceLink).filter(HypothesisEvidenceLink.hypothesis_id == h.id).all()
            sup_evs = [
                {
                    "id": ev_by_id[lnk.evidence_pack_item_id].id,
                    "passage_id": ev_by_id[lnk.evidence_pack_item_id].passage_id,
                    "source_id": ev_by_id[lnk.evidence_pack_item_id].source_id,
                    "evidence_category": ev_by_id[lnk.evidence_pack_item_id].evidence_category,
                    "retrieval_method": ev_by_id[lnk.evidence_pack_item_id].retrieval_method,
                }
                for lnk in links
                if lnk.relation == "SUPPORTS" and lnk.evidence_pack_item_id in ev_by_id
            ]
            con_evs = [
                {
                    "id": ev_by_id[lnk.evidence_pack_item_id].id,
                    "passage_id": ev_by_id[lnk.evidence_pack_item_id].passage_id,
                    "source_id": ev_by_id[lnk.evidence_pack_item_id].source_id,
                    "evidence_category": ev_by_id[lnk.evidence_pack_item_id].evidence_category,
                    "retrieval_method": ev_by_id[lnk.evidence_pack_item_id].retrieval_method,
                }
                for lnk in links
                if lnk.relation == "CONTRADICTS" and lnk.evidence_pack_item_id in ev_by_id
            ]
            enqueue_graph_projection(
                db=self.db,
                entity_type="Hypothesis",
                entity_id=h.id,
                operation="S4_UPSERT_HYPOTHESIS",
                payload={
                    "hypothesis_id": h.id,
                    "workflow_id": wf.id,
                    "decode_run_id": h.decode_run_id,
                    "matrix_version_id": h.matrix_version_id,
                    "matrix_exemplar_id": h.matrix_exemplar_id,
                    "status": h.status,
                    "poem_match_type": h.poem_match_type,
                    "hard_constraints_passed": h.hard_constraints_passed,
                    "matched_verse_ids": [v.get("verse_id") for v in (h.relevant_poem_verses_json or []) if v.get("verse_id")],
                    "supporting_evidence": sup_evs,
                    "contradicting_evidence": con_evs,
                },
            )

        # 8. Decide workflow routing state (ABSTAINED / NEEDS_MORE_EVIDENCE / ADVERSARIAL_VERIFICATION)
        verdicts = [vr.verdict for vr in vruns]
        if all(v == "FAIL" for v in verdicts):
            self._transition(
                wf,
                "ABSTAINED",
                "adversarial_verifier",
                "All hypotheses failed deterministic constraints or adversarial checks; workflow abstains from claiming a decoding.",
            )
        elif all(v in ("INCONCLUSIVE", "FAIL") for v in verdicts):
            self._transition(
                wf,
                "ABSTAINED",
                "adversarial_verifier",
                "Insufficient evidence to confirm any hypothesis; abstention recorded per integrity policy.",
            )
        else:
            self._transition(
                wf,
                "NEEDS_MORE_EVIDENCE",
                "adversarial_verifier",
                "Verification completed with findings awaiting specialist human review or additional historical evidence.",
            )

        # 9. Generate immutable 27-section Research Report v1
        report = self.generate_research_report(wf)
        self._transition(
            wf,
            "REPORT_PUBLISHED",
            "orchestrator",
            f"Immutable ResearchReport v{report.version_number} published (sha256={report.report_hash[:12]}...).",
            output_ref=report.id,
        )
        wf.completed_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(wf)
        return wf

    def run_verification_stage(
        self,
        wf: ResearchWorkflow,
        *,
        persisted_hyps: list[Hypothesis] | None = None,
        constraints_by_hyp: dict[str, list[ConstraintResult]] | None = None,
        ev_pack: EvidencePack | None = None,
        ev_items: list[EvidencePackItem] | None = None,
        decode_run: DecodeRun | None = None,
        exemplar: MatrixExemplar | None = None,
        budget: WorkflowBudgetConfig | None = None,
        task_id_holder: list[str | None] | None = None,
    ) -> list[VerificationRun]:
        """Execute (or re-execute) deterministic constraints + Adversarial Verifier on a workflow."""
        if persisted_hyps is None:
            persisted_hyps = (
                self.db.query(Hypothesis)
                .filter(Hypothesis.workflow_id == wf.id)
                .order_by(Hypothesis.rank_order.asc())
                .all()
            )
        if decode_run is None and wf.decode_run_id:
            decode_run = self.db.query(DecodeRun).filter(DecodeRun.id == wf.decode_run_id).first()
        if exemplar is None and wf.matrix_exemplar_id:
            exemplar = self.db.query(MatrixExemplar).filter(MatrixExemplar.id == wf.matrix_exemplar_id).first()
        if ev_pack is None:
            ev_pack = (
                self.db.query(EvidencePack)
                .filter(EvidencePack.workflow_id == wf.id)
                .order_by(EvidencePack.version.desc())
                .first()
            )
        if ev_items is None:
            ev_items = (
                self.db.query(EvidencePackItem).filter(EvidencePackItem.evidence_pack_id == ev_pack.id).all()
                if ev_pack
                else []
            )
        if constraints_by_hyp is None:
            constraints_by_hyp = {
                h.id: self.db.query(ConstraintResult)
                .filter(ConstraintResult.workflow_id == wf.id, ConstraintResult.hypothesis_id == h.id)
                .all()
                for h in persisted_hyps
            }

        budget = budget or WorkflowBudgetConfig(**(wf.budget_config_json or {}))
        task_id_holder = task_id_holder or [None]
        vruns: list[VerificationRun] = []

        def _do_verify():
            out_list = []
            for h in persisted_hyps:
                vr, flist = run_adversarial_verification(
                    self.db,
                    workflow_id=wf.id,
                    hypothesis=h,
                    constraint_results=constraints_by_hyp.get(h.id, []),
                    evidence_pack=ev_pack,
                    evidence_items=ev_items,
                    decode_run=decode_run,
                    matrix_exemplar=exemplar,
                )
                vruns.append(vr)
                out_list.append({"hypothesis_id": h.id, "verdict": vr.verdict, "findings": len(flist)})
            return {"verification_runs": out_list}

        _, t_adv = self._run_agent_task(
            wf,
            budget,
            "adversarial_verifier",
            "challenge_all_hypotheses",
            {"hypothesis_count": len(persisted_hyps)},
            task_id_holder,
            _do_verify,
        )
        self._transition(
            wf,
            "ADVERSARIAL_VERIFICATION",
            "adversarial_verifier",
            f"Adversarial verification completed across {len(vruns)} hypothesis candidate(s).",
            task_id=t_adv.id,
        )
        self.db.commit()
        return vruns

    def record_human_decision(
        self,
        wf: ResearchWorkflow,
        *,
        decision: str,
        decided_by: str,
        explanation: str,
        hypothesis_id: str | None = None,
        assumptions_acknowledged: list[str] | None = None,
    ) -> tuple[ResearchDecision, ResearchReport]:
        """Record an auditable human decision (ACCEPTED | REJECTED | NEEDS_MORE_EVIDENCE | ABSTAINED).

        Requires non-empty explanation. Blocks ACCEPTED if the chosen hypothesis failed hard constraints.
        Publishes a new immutable ResearchReport version (previous report versions are never overwritten).
        """
        if not explanation or len(explanation.strip()) < 5:
            raise ValueError("Human acceptance, rejection, or abstention requires a clear non-empty explanation.")
        valid_decisions = {"ACCEPTED", "REJECTED", "NEEDS_MORE_EVIDENCE", "ABSTAINED"}
        if decision not in valid_decisions:
            raise ValueError(f"Invalid decision '{decision}'; must be one of {sorted(valid_decisions)}.")

        target_hyp = None
        if hypothesis_id:
            target_hyp = (
                self.db.query(Hypothesis)
                .filter(Hypothesis.id == hypothesis_id, Hypothesis.workflow_id == wf.id)
                .first()
            )
            if target_hyp is None:
                raise LookupError("Hypothesis not found in workflow.")
            if decision == "ACCEPTED" and not target_hyp.hard_constraints_passed:
                raise PermissionError(
                    "Cannot ACCEPT a hypothesis that failed deterministic hard constraints. "
                    "Hard constraint failures cannot be overridden by language or poem similarity."
                )
            target_hyp.status = decision

        latest_pack = (
            self.db.query(EvidencePack)
            .filter(EvidencePack.workflow_id == wf.id)
            .order_by(EvidencePack.version.desc())
            .first()
        )
        dec = ResearchDecision(
            id=str(uuid.uuid4()),
            workflow_id=wf.id,
            hypothesis_id=target_hyp.id if target_hyp else None,
            decision=decision,
            decided_by=decided_by,
            explanation=explanation.strip(),
            assumptions_acknowledged_json=assumptions_acknowledged or [],
            evidence_snapshot_hash=latest_pack.corpus_snapshot_hash if latest_pack else None,
        )
        self.db.add(dec)
        self.db.flush()

        self._transition(wf, decision, decided_by, explanation.strip(), output_ref=dec.id)
        report = self.generate_research_report(wf)
        self._transition(
            wf,
            "REPORT_PUBLISHED",
            "orchestrator",
            f"Immutable ResearchReport v{report.version_number} published after human decision '{decision}'.",
            output_ref=report.id,
        )
        self.db.commit()
        self.db.refresh(dec)
        return dec, report

    def generate_research_report(self, wf: ResearchWorkflow) -> ResearchReport:
        """Build and persist an immutable, versioned 27-section Traceable Research Report (Section 18)."""
        prev_count = self.db.query(ResearchReport).filter(ResearchReport.workflow_id == wf.id).count()
        version_no = prev_count + 1

        ref_doc = (
            self.db.query(ReferenceDocument).filter(ReferenceDocument.id == wf.reference_document_id).first()
            if wf.reference_document_id
            else None
        )
        exemplar = (
            self.db.query(MatrixExemplar).filter(MatrixExemplar.id == wf.matrix_exemplar_id).first()
            if wf.matrix_exemplar_id
            else None
        )
        anns = (
            self.db.query(MatrixAnnotation).filter(MatrixAnnotation.exemplar_id == exemplar.id).all()
            if exemplar
            else []
        )
        decode_run = (
            self.db.query(DecodeRun).filter(DecodeRun.id == wf.decode_run_id).first()
            if wf.decode_run_id
            else None
        )
        mv = (
            self.db.query(MatrixVersion).filter(MatrixVersion.id == decode_run.matrix_version_id).first()
            if decode_run
            else None
        )
        matrix = self.db.query(Matrix).filter(Matrix.id == mv.matrix_id).first() if mv else None
        pos = (
            self.db.query(Position).filter(Position.id == decode_run.position_id).first()
            if decode_run
            else None
        )
        bv = (
            self.db.query(BandhaVersion).filter(BandhaVersion.id == decode_run.bandha_version_id).first()
            if decode_run
            else None
        )
        map_ver = (
            self.db.query(MappingVersion).filter(MappingVersion.id == decode_run.mapping_version_id).first()
            if (decode_run and decode_run.mapping_version_id)
            else None
        )
        poem_doc = (
            self.db.query(PoemDocument).filter(PoemDocument.id == wf.poem_document_id).first()
            if wf.poem_document_id
            else None
        )
        pack = (
            self.db.query(EvidencePack)
            .filter(EvidencePack.workflow_id == wf.id)
            .order_by(EvidencePack.version.desc())
            .first()
        )
        ev_items = (
            self.db.query(EvidencePackItem).filter(EvidencePackItem.evidence_pack_id == pack.id).all()
            if pack
            else []
        )
        hyps = (
            self.db.query(Hypothesis)
            .filter(Hypothesis.workflow_id == wf.id)
            .order_by(Hypothesis.rank_order.asc())
            .all()
        )
        c_results = self.db.query(ConstraintResult).filter(ConstraintResult.workflow_id == wf.id).all()
        vruns = self.db.query(VerificationRun).filter(VerificationRun.workflow_id == wf.id).all()
        vrun_ids = [vr.id for vr in vruns]
        vfindings = (
            self.db.query(VerificationFinding).filter(VerificationFinding.verification_run_id.in_(vrun_ids)).all()
            if vrun_ids
            else []
        )
        decisions = (
            self.db.query(ResearchDecision)
            .filter(ResearchDecision.workflow_id == wf.id)
            .order_by(ResearchDecision.created_at.desc())
            .all()
        )
        tasks = self.db.query(AgentTask).filter(AgentTask.workflow_id == wf.id).order_by(AgentTask.started_at.asc()).all()
        events = (
            self.db.query(AgentExecutionEvent)
            .filter(AgentExecutionEvent.workflow_id == wf.id)
            .order_by(AgentExecutionEvent.created_at.asc())
            .all()
        )
        tool_calls = (
            self.db.query(AgentToolCall)
            .filter(AgentToolCall.workflow_id == wf.id)
            .order_by(AgentToolCall.created_at.asc())
            .all()
        )

        # Collect matched poem verses & bibliography
        matched_verses = []
        for h in hyps:
            for rv in (h.relevant_poem_verses_json or []):
                matched_verses.append({**rv, "hypothesis_id": h.id, "match_classification": h.poem_match_type})

        supporting_ev = [
            {
                "id": e.id,
                "category": e.evidence_category,
                "source_id": e.source_id,
                "witness_id": e.witness_id,
                "passage_id": e.passage_id,
                "poem_verse_id": e.poem_verse_id,
                "page_or_folio": e.source_page_or_folio,
                "reliability": e.source_reliability,
                "reviewer_status": e.reviewer_status,
                "explanation": e.relevance_explanation,
            }
            for e in ev_items
            if e.evidence_category in ("DIRECT_SUPPORT", "CONTEXTUAL_SUPPORT")
        ]
        contradicting_ev = [
            {
                "id": e.id,
                "category": e.evidence_category,
                "source_id": e.source_id,
                "page_or_folio": e.source_page_or_folio,
                "explanation": e.relevance_explanation,
                "text": e.original_text,
            }
            for e in ev_items
            if e.evidence_category in ("DIRECT_CONTRADICTION", "CONTEXTUAL_CONTRADICTION")
        ]

        # Build all 27 mandatory Section 18 sections explicitly!
        sections = {
            "01_research_question": wf.research_question,
            "02_original_source_pdf": (
                {
                    "reference_document_id": ref_doc.id,
                    "filename": ref_doc.filename,
                    "sha256": ref_doc.sha256,
                    "page_count": ref_doc.page_count,
                    "storage_uri": ref_doc.storage_uri,
                }
                if ref_doc
                else None
            ),
            "03_pdf_page_and_printed_page_references": {
                "pdf_page_index": exemplar.pdf_page_index if exemplar else None,
                "printed_page_number": exemplar.printed_page_number if exemplar else None,
                "poem_page_indices": poem_doc.page_indices_json if poem_doc else [],
            },
            "04_matrix_exemplar": (
                {
                    "exemplar_id": exemplar.id,
                    "layout_classification": exemplar.layout_classification,
                    "review_status": exemplar.review_status,
                    "version": exemplar.version,
                    "page_image_uri": exemplar.page_image_uri,
                    "overlay_uri": exemplar.overlay_uri,
                }
                if exemplar
                else None
            ),
            "05_matrix_geometry_and_annotations": (
                {
                    "detected_dimensions": [exemplar.detected_rows, exemplar.detected_cols],
                    "verified_dimensions": [exemplar.verified_rows, exemplar.verified_cols],
                    "coordinate_system": exemplar.coordinate_system,
                    "annotation_count": len(anns),
                    "unresolved_annotation_count": sum(1 for a in anns if a.interpretation_status == "UNRESOLVED"),
                    "annotations": [
                        {
                            "id": a.id,
                            "type": a.annotation_type,
                            "colour_hex": a.approximate_colour_hex,
                            "boundary": a.associated_boundary,
                            "status": a.interpretation_status,
                        }
                        for a in anns[:30]
                    ],
                }
                if exemplar
                else None
            ),
            "06_matrix_version": (
                {
                    "matrix_id": matrix.id if matrix else None,
                    "matrix_version_id": mv.id,
                    "version_number": mv.version_number,
                    "dimensions": [matrix.rows, matrix.columns] if matrix else None,
                    "approved_at": mv.approved_at.isoformat() if mv.approved_at else None,
                }
                if mv
                else None
            ),
            "07_starting_position": (
                {
                    "position_id": pos.id,
                    "row": pos.row_no,
                    "col": pos.col_no,
                    "coordinate_system": pos.coordinate_system,
                    "selection_kind": pos.selection_kind,
                    "source_status": pos.source_status,
                }
                if pos
                else None
            ),
            "08_bandha_and_version": (
                {
                    "bandha_id": bv.bandha_id,
                    "bandha_version_id": bv.id,
                    "version": bv.version,
                    "plugin_name": bv.plugin_name,
                    "plugin_version": bv.plugin_version,
                    "review_status": bv.review_status,
                }
                if bv
                else None
            ),
            "09_traversal_path": (
                {
                    "path_hash": (decode_run.traversal_json or {}).get("path_hash"),
                    "path_length": (decode_run.traversal_json or {}).get("path_length"),
                    "coordinates_preview": ((decode_run.traversal_json or {}).get("coordinates") or [])[:50],
                }
                if decode_run
                else None
            ),
            "10_extracted_sequence": (
                {
                    "complete": (decode_run.extraction_json or {}).get("complete"),
                    "extraction_hash": (decode_run.extraction_json or {}).get("extraction_hash"),
                    "values_preview": ((decode_run.extraction_json or {}).get("values") or [])[:50],
                    "missing_steps": (decode_run.extraction_json or {}).get("missing_steps") or [],
                }
                if decode_run
                else None
            ),
            "11_mapping_version_and_trace": (
                {
                    "mapping_version_id": map_ver.id if map_ver else None,
                    "version": map_ver.version if map_ver else None,
                    "review_status": map_ver.review_status if map_ver else None,
                    "substitution_status": (decode_run.substitution_json or {}).get("status"),
                    "trace_preview": ((decode_run.substitution_json or {}).get("trace") or [])[:50],
                }
                if decode_run
                else None
            ),
            "12_candidate_output": {
                "decode_run_id": decode_run.id if decode_run else None,
                "output_status": decode_run.output_status if decode_run else "NO_DECODE_RUN",
                "decision": decode_run.decision if decode_run else "ABSTAIN",
                "output_text": decode_run.output_text if decode_run else None,
            },
            "13_poem_transcription_version": (
                {
                    "poem_document_id": poem_doc.id,
                    "title": poem_doc.title,
                    "review_status": poem_doc.review_status,
                    "verses_total": self.db.query(PoemVerse).filter(PoemVerse.poem_document_id == poem_doc.id).count(),
                    "verses_reviewed": self.db.query(PoemVerse)
                    .filter(PoemVerse.poem_document_id == poem_doc.id, PoemVerse.reviewer_status.in_(["REVIEWED", "APPROVED"]))
                    .count(),
                }
                if poem_doc
                else None
            ),
            "14_candidate_poem_matches": matched_verses,
            "15_exact_verse_and_page_references": [
                {
                    "verse_id": m.get("verse_id"),
                    "verse_number": m.get("verse_number"),
                    "pdf_page_index": m.get("pdf_page_index"),
                    "printed_page_number": m.get("printed_page_number"),
                    "match_type": m.get("match_type"),
                    "original_image_region_uri": m.get("original_image_region_uri"),
                }
                for m in matched_verses
            ],
            "16_historical_context": {
                "evidence_pack_id": pack.id if pack else None,
                "corpus_snapshot_hash": pack.corpus_snapshot_hash if pack else None,
                "retrieval_plan": pack.retrieval_plan_json if pack else [],
                "negative_searches": pack.negative_searches_json if pack else [],
            },
            "17_language_and_script_analysis": [
                {
                    "hypothesis_id": h.id,
                    "candidate_language_variety": h.candidate_language_variety,
                    "candidate_script": h.candidate_script,
                }
                for h in hyps
            ],
            "18_supporting_evidence": supporting_ev,
            "19_contradictory_evidence": contradicting_ev,
            "20_hard_constraint_results": [
                {
                    "hypothesis_id": c.hypothesis_id,
                    "code": c.constraint_code,
                    "name": c.constraint_name,
                    "passed": c.passed,
                    "trace": c.failure_trace_json,
                }
                for c in c_results
            ],
            "21_adversarial_verification": {
                "runs": [
                    {"id": vr.id, "hypothesis_id": vr.hypothesis_id, "verdict": vr.verdict, "summary": vr.summary, "checks": vr.checks_executed_json}
                    for vr in vruns
                ],
                "findings": [
                    {
                        "id": f.id,
                        "hypothesis_id": f.hypothesis_id,
                        "code": f.finding_code,
                        "severity": f.severity,
                        "category": f.category,
                        "blocking": f.blocking,
                        "description": f.description,
                        "counterexample": f.counterexample_json,
                    }
                    for f in vfindings
                ],
            },
            "22_alternative_hypotheses": [
                {
                    "id": h.id,
                    "rank_order": h.rank_order,
                    "status": h.status,
                    "candidate_text": h.candidate_text,
                    "candidate_language_variety": h.candidate_language_variety,
                    "candidate_script": h.candidate_script,
                    "poem_match_type": h.poem_match_type,
                    "hard_constraints_passed": h.hard_constraints_passed,
                    "soft_evidence_scores": h.soft_evidence_scores_json,
                    "assumptions": h.assumptions_json,
                }
                for h in hyps
            ],
            "23_unresolved_questions": sorted(
                {str(q) for h in hyps for q in (h.unresolved_questions_json or [])}
                | {str(q) for q in (exemplar.unresolved_questions_json if exemplar else [])}
            ),
            "24_final_decision": (
                {
                    "decision": decisions[0].decision,
                    "decided_by": decisions[0].decided_by,
                    "explanation": decisions[0].explanation,
                    "hypothesis_id": decisions[0].hypothesis_id,
                    "decided_at": decisions[0].created_at.isoformat(),
                }
                if decisions
                else {
                    "decision": wf.state,
                    "decided_by": "orchestrator_automated_routing",
                    "explanation": "No human decision recorded yet; workflow routed automatically pending specialist review or abstention.",
                }
            ),
            "25_bibliography": [
                {
                    "source_id": e.source_id,
                    "witness_id": e.witness_id,
                    "page_or_folio": e.source_page_or_folio,
                    "reliability": e.source_reliability,
                }
                for e in ev_items
                if e.source_id or e.witness_id
            ]
            + (
                [
                    {
                        "source_type": "SUPPLIED_REFERENCE_PDF",
                        "filename": ref_doc.filename,
                        "sha256": ref_doc.sha256,
                        "pages": ref_doc.page_count,
                    }
                ]
                if ref_doc
                else []
            ),
            "26_full_provenance_manifest": {
                "workflow_id": wf.id,
                "report_version": version_no,
                "input_manifest": wf.input_manifest_json,
                "decode_integrity_hash": decode_run.integrity_hash if decode_run else None,
                "evidence_corpus_snapshot_hash": pack.corpus_snapshot_hash if pack else None,
            },
            "27_agent_execution_and_audit_summary": {
                "budget_config": wf.budget_config_json,
                "budget_usage": wf.budget_usage_json,
                "agent_tasks": [
                    {
                        "id": t.id,
                        "agent_name": t.agent_name,
                        "task_type": t.task_type,
                        "status": t.status,
                        "schema_valid": t.schema_valid,
                        "duration_ms": t.duration_ms,
                        "tool_calls_count": t.tool_calls_count,
                    }
                    for t in tasks
                ],
                "state_transitions_count": len(events),
                "tool_calls_count": len(tool_calls),
            },
        }

        report_hash = _sha256_canonical(sections)
        storage_uri = None
        try:
            settings = get_settings()
            storage = get_storage()
            key = f"research_reports/{wf.id}/report_v{version_no}_{report_hash[:12]}.json"
            stored = storage.put_bytes(
                settings.minio_bucket_exports,
                key,
                json.dumps(sections, ensure_ascii=False, indent=2).encode("utf-8"),
                content_type="application/json",
                immutable=True,
            )
            storage_uri = stored.uri
        except Exception:  # noqa: BLE001
            storage_uri = None

        report = ResearchReport(
            id=str(uuid.uuid4()),
            workflow_id=wf.id,
            version_number=version_no,
            report_hash=report_hash,
            sections_json=sections,
            storage_uri=storage_uri,
        )
        self.db.add(report)
        self.db.flush()
        return report
