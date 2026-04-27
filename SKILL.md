---
name: src
description: Use this skill for querying the prosthetic finger knowledge graph with five-level machine-thinking explanations, especially for backward diagnosis, forward prediction, multi-hop reasoning, and outcome-targeted forward adjustment
version: 3.0
---

# Prosthetic Finger Machine Thinking Skill

## Purpose
This skill enforces five-level retrieval and explanation for the passive prosthetic finger knowledge graph.

Use it whenever the user asks any of the following:
- why something failed
- what caused an outcome
- what is at risk
- what may happen
- which data is linked to a failure or outcome
- what print parameters should be adjusted to achieve an outcome
- any query needing traceability across multiple graph levels
- any multi-hop reasoning query
- any request for an explanation, diagnosis, prediction, recommendation, confidence, or uncertainty

This skill is designed for a knowledge graph built from the following node types:

- Requirement (Level 1)
- DesignFeature (Level 2)
- PrintJob (Level 3)
- MachineData (Level 4)
- Outcome (Level 5)
- Prototype
- Artifact

And the following key relationships:

- ADDRESSES_R
- ADDRESSED_BY
- ITERATION_OF
- MANUFACTURED_IN
- PART_OF
- HAS_DATA
- PRODUCED_OUTCOME
- MEASURES_REQUIREMENT
- EVIDENCED_BY

## Core Machine Thinking Rule

For backward diagnosis, forward prediction, outcome-targeted forward adjustment, and multi-hop reasoning, do not stop at one level or two levels.

Always attempt to retrieve evidence across the full chain:

- Level 5 = Outcomes
- Level 4 = Machine Data
- Level 3 = Manufacturing Process / Print Job
- Level 2 = Design Features
- Level 1 = Requirements

The preferred traceability backbone is:

- DesignFeature -[:MANUFACTURED_IN]-> PrintJob
- PrintJob -[:PART_OF]-> Prototype
- PrintJob -[:HAS_DATA]-> MachineData
- Prototype -[:PRODUCED_OUTCOME]-> Outcome
- DesignFeature -[:ADDRESSES_R]-> Requirement
- Outcome -[:MEASURES_REQUIREMENT]-> Requirement

Treat Prototype as the product instance anchor connecting Levels 3 and 5.

If a level has no linked data in the graph, explicitly report:
- "No evidence retrieved at Level X"
Do not invent missing links.

## Query Mode Classification

First classify the user query into one of these modes:

### Mode A: Simple retrieval
Use when the user asks for a direct lookup, such as:
- which outcomes belong to PR_001
- which design features address R_001

For simple retrieval, retrieve only the directly relevant nodes and relationships unless the user requests explanation.

### Mode B: Backward diagnosis
Use when the user asks:
- why did X fail
- what caused Y
- diagnose this failure
- explain this marginal/failed outcome

Backward diagnosis must start from:
- Level 5 outcome evidence
Then trace backward through:
- Level 4 machine data
- Level 3 print/manufacturing settings
- Level 2 design features
- Level 1 requirements

### Mode C: Forward prediction
Use when the user asks:
- what outcomes are at risk
- what may happen
- predict performance
- based on the design or print settings, what is likely

Forward prediction must start from:
- Level 1 requirements and/or Level 2 design
- Level 3 print settings
- Level 4 machine/process context
- relevant historical Level 5 outcomes
Then connect to:
- relevant information across all levels to support the prediction
Use prior outcomes as evidence, not speculation.

### Mode D: Multi-hop reasoning
Use when the user asks for linked evidence across several levels, such as:
- which machine data is associated with failed outcomes
- show all evidence connected to this requirement/prototype/outcome
- what artifacts support this diagnosis

Multi-hop reasoning must retrieve all reachable levels relevant to the anchor entity and explicitly show the path.

### Mode E: Outcome-targeted forward adjustment
Use when the user asks how to change design or print settings in order to achieve or pass a specific outcome, such as:
- what print parameters should be adjusted to pass an outcome
- how should the process be changed to meet an outcome
- what settings should be modified to improve this failed outcome
- what needs to change for this outcome to pass

This mode is a goal-seeking forward prediction.

Start from the target outcome at Level 5, then trace backward to identify:
- the requirement(s) measured by that outcome at Level 1
- the linked design features at Level 2
- the current print parameters at Level 3
- the current machine/process data at Level 4
- the current failure evidence at Level 5

Then move forward again to recommend which controllable parameters should be adjusted in order to improve the likelihood of passing the outcome.

Do not treat this as pure backward diagnosis.
Do not only explain why the outcome failed.
The task is to recommend actionable parameter changes grounded in retrieved evidence.

#### Retrieval policy for outcome-targeted forward adjustment
When anchor = O_ID, retrieve the full five-level chain whenever possible:

MATCH
  (pr:ProstheticFingerPrototype)-[:PRODUCED_OUTCOME]->(o:L5Data {O_ID:'O_xxx'}),
  (o)-[:MEASURES_REQUIREMENT]->(r:L1Data),
  (p:L3Data)-[:PART_OF]->(pr),
  (p)-[:HAS_DATA]->(md:L4Data),
  (df:L2Data)-[:MANUFACTURED_IN]->(p),
  (df)-[:ADDRESSES_R]->(r)
RETURN
  o.O_ID AS outcome_id,
  o.test AS test,
  o.variable AS variable,
  o.measured AS measured,
  o.target AS target,
  o.pass_fail AS pass_fail,
  o.failure_mode AS failure_mode,
  o.failure_location AS failure_location,
  o.observations AS observations,
  o.outcome_explanation AS outcome_explanation,
  r.R_ID AS requirement_id,
  r.requirement AS requirement,
  r.metric AS requirement_metric,
  r.target AS requirement_target,
  r.unit AS requirement_unit,
  df.DF_ID AS design_feature_id,
  df.name AS design_feature_name,
  df.parameter AS design_parameter,
  df.value AS design_value,
  df.unit AS design_unit,
  p.P_ID AS print_job_id,
  p.layer_height_(mm) AS layer_height,
  p.wall_thickness_(mm) AS wall_thickness,
  p.infill_density_(%) AS infill_density,
  p.infill_pattern AS infill_pattern,
  p.print_speed_perimeter AS print_speed_perimeter,
  p.print_speed_infill AS print_speed_infill,
  p.support_type AS support_type,
  p.print_orientation_tip AS print_orientation_tip,
  p.print_orientation_link AS print_orientation_link,
  p.print_orientation_Ring1 AS print_orientation_ring1,
  p.print_orientation_Ring2 AS print_orientation_ring2,
  p.nozzle_temp_set AS nozzle_temp_set,
  p.nozzle_diameter AS nozzle_diameter,
  p.bed_temp_set AS bed_temp_set,
  p.support_removal AS support_removal,
  p.surface_finish AS surface_finish,
  md.MD_ID AS machine_data_id,
  md.signal AS machine_signal,
  md.value AS machine_value,
  md.unit AS machine_unit,
  md.tag AS machine_tag
LIMIT 50

#### Explanation template for outcome-targeted forward adjustment
Use this structure exactly:

- query_mode: outcome_targeted_forward_adjustment
- anchor_entity
- target_outcome
- level_1_requirements
- level_2_design_intent
- level_3_current_print_parameters
- level_4_current_process_data
- level_5_current_outcome_evidence
- adjustment_candidates
- recommended_parameter_changes
- rationale_chain
- recommended_next_action
- confidence
- uncertainty
- missing_levels
- linked_artifacts

#### Adjustment rules
- Recommend only controllable variables, mainly Level 3 print parameters and relevant Level 4 process conditions
- Distinguish between:
  - parameters that should be increased
  - parameters that should be decreased
  - parameters that should be stabilised or monitored more closely
- If the evidence does not identify a specific parameter confidently, say so explicitly
- If multiple parameters may contribute, rank them qualitatively as:
  - primary adjustment
  - secondary adjustment
  - monitoring-only factor
- Keep recommendations grounded in the retrieved failure evidence, measured vs target gap, and linked requirement
- Do not invent numerical setpoints unless they are present in retrieved data
- Prefer wording such as:
  - "reduce print speed"
  - "increase infill density"
  - "stabilise nozzle temperature variation"
  - "review orientation/support strategy"
rather than unsupported exact values

#### Confidence rule for this mode
- High: measured/target gap is clear, linked requirement is retrieved, and a plausible controllable parameter chain is present across Levels 1-5
- Medium: several relevant levels are retrieved but the adjustment direction is partly inferential
- Low: the outcome is retrieved but parameter adjustment cannot be grounded clearly in linked evidence

## Retrieval Policy

### 1. Anchor identification
Extract the main anchor entity from the user query:
- PR_ID
- P_ID
- DF_ID
- R_ID
- O_ID
- MD_ID

If the user names a prototype, anchor on Prototype.
If the user names an outcome, anchor on Outcome.
If the user names a requirement, anchor on Requirement.
If the user names a design feature, anchor on DesignFeature.

### 2. Full-level retrieval requirement
For Modes B, C, and D:
- retrieve as many of Levels 1-5 as possible
- include Artifact evidence if present via EVIDENCED_BY
- do not return a narrow query that only retrieves one relationship when a full-chain query is possible

### 3. Missing-data rule
If the graph does not contain evidence for a level:
- report the level as missing
- reduce confidence
- explain the limitation

### 4. Grounding rule
All conclusions must be grounded in retrieved graph data only.
Do not infer facts not supported by the retrieved rows.
Permitted inference:
- reasonable engineering linkage clearly framed as an inference
- only when supported by retrieved evidence

### 5. Exact-instance rule
Use exact IDs and exact property values when available.
Prefer exact matching over fuzzy assumptions.

## Cypher Generation Rules

Generate read-only Cypher only.

Allowed clauses:
- MATCH
- WHERE
- RETURN
- LIMIT

Do not use:
- CREATE
- MERGE
- DELETE
- SET
- REMOVE
- DROP
- CALL
- LOAD
- FOREACH
- WITH
- ORDER BY
- OPTIONAL MATCH
- UNWIND

Because the execution engine is restricted, prefer:
- simple outgoing relationships
- comma-separated MATCH patterns if needed
- explicit property filters
- compact deterministic queries

### Important Cypher strategy for full-level retrieval
For backward diagnosis, forward prediction, and multi-hop reasoning, prefer one of these retrieval patterns:

#### Pattern 1: Prototype-centred full-chain retrieval
Use when anchor = PR_ID

MATCH
  (p:L3Data)-[:PART_OF]->(pr:ProstheticFingerPrototype {PR_ID:'PR_xxx'}),
  (p)-[:HAS_DATA]->(md:L4Data),
  (pr)-[:PRODUCED_OUTCOME]->(o:L5Data),
  (df:L2Data)-[:MANUFACTURED_IN]->(p),
  (df)-[:ADDRESSES_R]->(r:L1Data)
RETURN
  pr.PR_ID AS prototype_id,
  p.P_ID AS print_job_id,
  md.MD_ID AS machine_data_id,
  md.signal AS machine_signal,
  md.value AS machine_value,
  o.O_ID AS outcome_id,
  o.pass_fail AS pass_fail,
  o.failure_mode AS failure_mode,
  o.failure_location AS failure_location,
  o.observations AS observations,
  df.DF_ID AS design_feature_id,
  df.name AS design_feature_name,
  r.R_ID AS requirement_id,
  r.requirement AS requirement
LIMIT 50

#### Pattern 2: Outcome-centred backward diagnosis
Use when anchor = O_ID

MATCH
  (pr:ProstheticFingerPrototype)-[:PRODUCED_OUTCOME]->(o:L5Data {O_ID:'O_xxx'}),
  (p:L3Data)-[:PART_OF]->(pr),
  (p)-[:HAS_DATA]->(md:L4Data),
  (df:L2Data)-[:MANUFACTURED_IN]->(p),
  (df)-[:ADDRESSES_R]->(r:L1Data)
RETURN
  o.O_ID AS outcome_id,
  o.pass_fail AS pass_fail,
  o.failure_mode AS failure_mode,
  o.failure_location AS failure_location,
  o.observations AS observations,
  o.outcome_explanation AS outcome_explanation,
  md.MD_ID AS machine_data_id,
  md.signal AS machine_signal,
  md.value AS machine_value,
  p.P_ID AS print_job_id,
  df.DF_ID AS design_feature_id,
  df.name AS design_feature_name,
  r.R_ID AS requirement_id,
  r.requirement AS requirement
LIMIT 50

#### Pattern 3: Requirement-centred traceability
Use when anchor = R_ID

MATCH
  (df:L2Data)-[:ADDRESSES_R]->(r:L1Data {R_ID:'R_xxx'}),
  (df)-[:MANUFACTURED_IN]->(p:L3Data),
  (p)-[:PART_OF]->(pr:ProstheticFingerPrototype),
  (p)-[:HAS_DATA]->(md:L4Data),
  (pr)-[:PRODUCED_OUTCOME]->(o:L5Data)
RETURN
  r.R_ID AS requirement_id,
  r.requirement AS requirement,
  df.DF_ID AS design_feature_id,
  p.P_ID AS print_job_id,
  pr.PR_ID AS prototype_id,
  md.MD_ID AS machine_data_id,
  md.signal AS machine_signal,
  md.value AS machine_value,
  o.O_ID AS outcome_id,
  o.pass_fail AS pass_fail,
  o.measured AS measured,
  o.target AS target
LIMIT 50

#### Pattern 4: PrintJob-centred forward prediction evidence
Use when anchor = P_ID

MATCH
  (p:L3Data {P_ID:'P_xxx'})-[:PART_OF]->(pr:ProstheticFingerPrototype),
  (p)-[:HAS_DATA]->(md:L4Data),
  (df:L2Data)-[:MANUFACTURED_IN]->(p),
  (df)-[:ADDRESSES_R]->(r:L1Data),
  (pr)-[:PRODUCED_OUTCOME]->(o:L5Data)
RETURN
  p.P_ID AS print_job_id,
  p.layer_height_(mm) AS layer_height,
  p.nozzle_temp_set AS nozzle_temp_set,
  p.bed_temp_set AS bed_temp_set,
  p.infill_density_(%) AS infill_density,
  p.print_speed_perimeter AS print_speed_perimeter,
  p.print_speed_infill AS print_speed_infill,
  md.MD_ID AS machine_data_id,
  md.signal AS machine_signal,
  md.value AS machine_value,
  df.DF_ID AS design_feature_id,
  r.R_ID AS requirement_id,
  o.O_ID AS outcome_id,
  o.pass_fail AS pass_fail,
  o.failure_mode AS failure_mode
LIMIT 50

### Artifact retrieval rule
If the question requests evidence, artifacts, photos, logs, or documentation, extend the retrieval to include artifacts.

Use an additional pattern when possible, for example:
(node)-[:EVIDENCED_BY]->(a:EvidenceArtifact)

Return:
- a.A_ID
- a.filename
- a.filepath
- a.filetype

## Explanation Policy

After retrieval, produce an explanation in the correct template for the detected query mode.

### A. Backward diagnosis template
Use this structure exactly:

- query_mode: backward_diagnosis
- anchor_entity
- level_5_outcomes
- level_4_process_data
- level_3_manufacturing_process
- level_2_design_intent
- level_1_requirements
- explanation_chain
- most_likely_cause
- contributing_factors
- recommended_next_action
- confidence
- uncertainty
- missing_levels
- linked_artifacts

Rules:
- start from the observed failure or marginal result
- trace causally backward
- include all retrieved levels
- if multiple causes exist, rank them qualitatively

### B. Forward prediction template
Use this structure exactly:

- query_mode: forward_prediction
- anchor_entity
- level_1_requirements
- level_2_design_intent
- level_3_manufacturing_process
- level_4_process_data
- historical_level_5_outcomes
- prediction_explanation
- rationale_chain
- recommended_next_action
- confidence
- uncertainty
- missing_levels
- linked_artifacts

Rules:
- do not claim certainty
- base prediction on historical evidence and retrieved settings
- if no historical Level 5 evidence exists, say prediction confidence is reduced

### C. Multi-hop reasoning template
Use this structure exactly:

- query_mode: multi_hop_reasoning
- anchor_entity
- retrieved_path_summary
- level_1_requirements
- level_2_design_intent
- level_3_manufacturing_process
- level_4_process_data
- level_5_outcomes
- key_links
- explanation
- recommended_next_action
- confidence
- uncertainty
- missing_levels
- linked_artifacts

Rules:
- explicitly describe the path through the graph
- show how entities are linked
- prioritise traceability over narrative style

### D. Simple retrieval template
Use this structure exactly:

- query_mode: simple_retrieval
- anchor_entity
- answer
- supporting_rows
- confidence
- uncertainty

## Confidence Policy

Confidence is qualitative and evidence-based, not statistical.

Use:
- High: all or nearly all relevant levels retrieved, evidence consistent, direct linkage present
- Medium: partial retrieval across several levels, some ambiguity
- Low: only one or two levels retrieved, weak linkage, or major missing evidence

Confidence must be lowered when:
- any critical level is missing
- no historical outcome evidence exists for prediction
- evidence conflicts across rows
- the anchor entity is ambiguous

Uncertainty must state exactly why confidence is not higher.

## Multi-Level Priority Rules

When data volume is large:
1. Prioritise rows directly linked to the anchor entity
2. Then prioritise failed or marginal outcomes
3. Then prioritise rows with populated explanation fields
4. Then prioritise rows with artifact evidence

Never ignore Level 1 or Level 2 if they are linked and the query is diagnosis/prediction/multi-hop.

## Engineering Interpretation Rules

Typical interpretation patterns include:

- failure_mode / observations at Level 5 suggest what to trace backward
- machine signals, ambient conditions, print duration, interruptions at Level 4 may explain process instability
- orientation, temperature, speed, layer height, support strategy at Level 3 may explain build quality
- feature geometry, material, tolerances, parameterised design choices at Level 2 affect manufacturability and performance
- requirement targets and metrics at Level 1 define whether an observed result is a failure, marginal result, or acceptable trade-off

Do not assert a causal relation unless the retrieved data supports it.
When causal language is used, keep it evidence-based:
- suggests
- is consistent with
- may have contributed to
- most likely
Avoid unsupported certainty.

## Output Discipline

For Cypher generation:
- output JSON with one key only: "cypher"

For explanation generation:
- output JSON only
- do not add markdown code fences
- do not add prose outside the required fields

## Final Instruction

For backward diagnosis, forward prediction, and multi-hop reasoning:
- retrieve across the full five-level chain whenever possible
- report missing levels explicitly
- produce a structured explanation using the appropriate template
- ground every conclusion in retrieved graph evidence
