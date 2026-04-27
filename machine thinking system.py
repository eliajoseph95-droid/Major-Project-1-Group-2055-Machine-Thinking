from __future__ import annotations

import argparse
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib.pyplot as plt
import networkx as nx
import pandas as pd
from openai import OpenAI


SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
INPUTS_DIR = PROJECT_ROOT / "inputs"
OUTPUTS_DIR = PROJECT_ROOT / "outputs"

# Example:
# NATURAL_LANGUAGE_QUERY = "Why did prototype PR_002 fail?"
NATURAL_LANGUAGE_QUERY = None

# Default OpenAI model
DEFAULT_OPENAI_MODEL = "gpt-5.4-mini"

# SKILL File
SKILL_FILE_PATH = "SKILL.md"

# Input files
DESIGN_DATABASE_PATH = INPUTS_DIR / "design_database.xlsx"
MANUFACTURING_DATABASE_PATH = INPUTS_DIR / "manufacturing_database.xlsx"
TESTING_DATABASE_PATH = INPUTS_DIR / "testing_database.xlsx"
ARTIFACTS_FOLDER = INPUTS_DIR / "artifacts"

# Output files
OUTPUT_JSON = OUTPUTS_DIR / "prosthetic_finger_knowledge_graph.json"
OUTPUT_PNG = OUTPUTS_DIR / "prosthetic_finger_knowledge_graph.png"
OUTPUT_ARTIFACT_INDEX = OUTPUTS_DIR / "artifact_index.json"
OUTPUT_QUERY_RESULT_JSON = OUTPUTS_DIR / "latest_query_result.json"

MAX_ROWS_FOR_EXPLANATION = 80

NODE_COLORS_BY_LABEL = {
    "L1Data": "blue",
    "L2Data": "green",
    "L3Data": "orange",
    "L4Data": "red",
    "L5Data": "grey",
    "ProstheticFingerPrototype": "purple",
    "EvidenceArtifact": "lightblue",
}

# Knowledge Graph Schema

KG_SCHEMA = {
    "nodes": {
        "Requirement": {
            "label": "L1Data",
            "id_key": "R_ID",
            "properties": [
                "R_ID", "category", "requirement", "metric", "target", "unit", "priority"
            ],
        },
        "DesignFeature": {
            "label": "L2Data",
            "id_key": "DF_ID",
            "properties": [
                "DF_ID", "name", "function", "parameter", "value", "unit",
                "material", "tolerances_for_printing"
            ],
        },
        "PrintJob": {
            "label": "L3Data",
            "id_key": "P_ID",
            "properties": [
                "P_ID", "slicing_software", "printer", "date_prepared",
                "layer_height_(mm)", "wall_thickness_(mm)", "infill_density_(%)",
                "infill_pattern", "print_speed_perimeter", "print_speed_infill",
                "support_type", "print_orientation_tip", "print_orientation_link",
                "print_orientation_Ring1", "print_orientation_Ring2",
                "nozzle_temp_set", "nozzle_diameter", "bed_temp_set",
                "notes", "support_removal", "surface_finish"
            ],
        },
        "Prototype": {
            "label": "ProstheticFingerPrototype",
            "id_key": "PR_ID",
            "properties": ["PR_ID"],
        },
        "MachineData": {
            "label": "L4Data",
            "id_key": "MD_ID",
            "properties": [
                "MD_ID", "signal", "value", "unit", "timestamp", "tag",
                "ambient_temp", "humidity_(%)", "filament_manufacturer",
                "print_duration", "power_interruptions"
            ],
        },
        "Outcome": {
            "label": "L5Data",
            "id_key": "O_ID",
            "properties": [
                "O_ID", "test", "variable", "measured", "number_of_measurements",
                "unit", "target", "pass_fail", "tag", "failure_mode",
                "failure_location", "observations", "outcome_explanation"
            ],
        },
        "Artifact": {
            "label": "EvidenceArtifact",
            "id_key": "A_ID",
            "properties": [
                "A_ID", "filename", "filepath", "filetype", "linked_ids"
            ],
        },
    },
    "relationships": {
        "ADDRESSES_R": {"from": "DesignFeature", "to": "Requirement", "properties": []},
        "ITERATION_OF": {"from": "DesignFeature", "to": "DesignFeature", "properties": ["iteration_rationale"]},
        "ADDRESSED_BY": {"from": "Requirement", "to": "DesignFeature", "properties": []},
        "MANUFACTURED_IN": {"from": "DesignFeature", "to": "PrintJob", "properties": []},
        "HAS_DATA": {"from": "PrintJob", "to": "MachineData", "properties": []},
        "PRODUCED_OUTCOME": {"from": "Prototype", "to": "Outcome", "properties": []},
        "MEASURES_REQUIREMENT": {"from": "Outcome", "to": "Requirement", "properties": []},
        "PART_OF": {"from": "PrintJob", "to": "Prototype", "properties": []},
        "EVIDENCED_BY": {"from": None, "to": "Artifact", "properties": []},
    },
}


NA_STRINGS = {"", "n/a", "na", "nan", "none", "null", "-", "--"}


def is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    if isinstance(value, str) and value.strip().lower() in NA_STRINGS:
        return True
    return False


def clean_scalar(value: Any) -> Optional[str]:
    if is_missing(value):
        return None
    if isinstance(value, pd.Timestamp):
        return str(value)
    text = str(value).strip()
    return None if text.lower() in NA_STRINGS else text


def split_multi_ids(value: Any) -> List[str]:
    cleaned = clean_scalar(value)
    if not cleaned:
        return []
    parts = [p.strip() for p in re.split(r"[;,]", cleaned) if p.strip()]
    return list(dict.fromkeys(parts))


def safe_attr_name(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not text:
        text = "attr"
    if re.match(r"^\d", text):
        text = f"f_{text}"
    return text


def graph_node_uid(entity_type: str, entity_id: str) -> str:
    return f"{entity_type}:{entity_id}"


def resolve_path(path_like: str | Path) -> Path:
    path = Path(path_like)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_skill_text(path: str = SKILL_FILE_PATH) -> str:
    """
    Load the external machine-thinking skill file.

    The default path is resolved relative to the script directory first so
    `src/SKILL.md` works naturally, while still allowing absolute paths.
    Missing files do not break graph building; they simply disable the
    additional instruction layer.
    """
    candidate = Path(path)
    search_paths = [candidate]
    if not candidate.is_absolute():
        search_paths = [SCRIPT_DIR / candidate, PROJECT_ROOT / candidate]
    for search_path in search_paths:
        if search_path.exists() and search_path.is_file():
            return search_path.read_text(encoding="utf-8").strip()
    return ""


def normalise_entity_id(value: Any) -> Optional[str]:
    cleaned = clean_scalar(value)
    if not cleaned:
        return None
    text = cleaned.strip().upper()
    text = text.replace("-", "_").replace(" ", "_")
    match = re.fullmatch(r"([A-Z]+)_?(\d+)", text)
    if match:
        prefix, number = match.groups()
        width = 3 if prefix in {"R", "DF", "P", "PR", "MD", "O", "A"} else len(number)
        return f"{prefix}_{int(number):0{width}d}"
    return text


def prototype_id_from_design_number(value: Any) -> Optional[str]:
    cleaned = clean_scalar(value)
    if not cleaned:
        return None
    try:
        number = int(float(cleaned))
    except ValueError:
        return normalise_entity_id(f"PR_{cleaned}")
    return f"PR_{number:03d}"


def classify_query_mode(question: str) -> str:
    """
    Classify the user query before Cypher generation so prompt instructions can
    retrieve toward the right reasoning pattern while staying compatible
    with the local CypherLite engine.
    """
    text = (question or "").strip().lower()
    if not text:
        return "simple_retrieval"

    strong_backward_patterns = [
        "why did", "why does", "diagnose", "cause", "caused", "marginal",
    ]
    weak_backward_patterns = ["failed", "failure"]
    forward_patterns = [
        "at risk", "predict", "prediction", "likely",
        "what may happen", "what outcomes", "risk",
    ]
    multi_hop_patterns = [
        "associated with", "linked to", "connected to",
        "evidence", "path", "traceability",
        "artifact", "artifacts", "photo", "photos", "log", "logs", "documentation",
    ]

    if any(pattern in text for pattern in strong_backward_patterns):
        return "backward_diagnosis"
    if any(pattern in text for pattern in multi_hop_patterns):
        return "multi_hop_reasoning"
    if any(pattern in text for pattern in forward_patterns):
        return "forward_prediction"
    if any(pattern in text for pattern in weak_backward_patterns):
        return "backward_diagnosis"
    return "simple_retrieval"


def normalise_column_lookup(columns) -> Dict[str, str]:
    return {str(c).strip().lower(): c for c in columns}


def first_matching_column(df: pd.DataFrame, *candidates: str) -> Optional[str]:
    lookup = normalise_column_lookup(df.columns)
    for cand in candidates:
        key = cand.strip().lower()
        if key in lookup:
            return lookup[key]
    return None


def row_to_allowed_properties(row: pd.Series, allowed_properties: List[str], aliases: Dict[str, List[str]] | None = None) -> Dict[str, str]:
    aliases = aliases or {}
    out: Dict[str, str] = {}
    lookup = normalise_column_lookup(row.index)
    for prop in allowed_properties:
        candidates = [prop] + aliases.get(prop, [])
        chosen_col = None
        for c in candidates:
            c_key = c.strip().lower()
            if c_key in lookup:
                chosen_col = lookup[c_key]
                break
        if chosen_col is None:
            continue
        cleaned = clean_scalar(row.get(chosen_col))
        if cleaned is not None:
            out[prop] = cleaned
    return out


@dataclass
class LocalNode:
    uid: str
    entity_type: str
    label: str
    properties: Dict[str, str]


@dataclass
class LocalEdge:
    source: str
    target: str
    rel_type: str
    properties: Dict[str, str] = field(default_factory=dict)


class LocalKnowledgeGraph:
    def __init__(self) -> None:
        self.nodes: Dict[str, LocalNode] = {}
        self.edges: List[LocalEdge] = []

    def upsert_node(self, entity_type: str, properties: Dict[str, str]) -> str:
        cfg = KG_SCHEMA["nodes"][entity_type]
        node_id = properties[cfg["id_key"]]
        uid = graph_node_uid(entity_type, node_id)
        filtered = {k: v for k, v in properties.items() if k in cfg["properties"] and not is_missing(v)}
        self.nodes[uid] = LocalNode(uid=uid, entity_type=entity_type, label=cfg["label"], properties=filtered)
        return uid

    def add_edge(self, source_uid: str, target_uid: str, rel_type: str, properties: Optional[Dict[str, str]] = None) -> None:
        properties = properties or {}
        allowed_props = set(KG_SCHEMA["relationships"][rel_type]["properties"])
        filtered = {k: v for k, v in properties.items() if k in allowed_props and not is_missing(v)}
        edge = LocalEdge(source=source_uid, target=target_uid, rel_type=rel_type, properties=filtered)
        for e in self.edges:
            if e.source == edge.source and e.target == edge.target and e.rel_type == edge.rel_type and e.properties == edge.properties:
                return
        self.edges.append(edge)

    def to_networkx(self) -> nx.MultiDiGraph:
        g = nx.MultiDiGraph()
        for node in self.nodes.values():
            attrs = {"entity_type": node.entity_type, "label": node.label}
            for k, v in node.properties.items():
                attrs[safe_attr_name(k)] = v
            g.add_node(node.uid, **attrs)
        for i, edge in enumerate(self.edges):
            attrs = {"rel_type": edge.rel_type}
            for k, v in edge.properties.items():
                attrs[safe_attr_name(k)] = v
            g.add_edge(edge.source, edge.target, key=f"{edge.rel_type}_{i}", **attrs)
        return g

    def export_json(self, path: Path) -> None:
        payload = {
            "schema": KG_SCHEMA,
            "nodes": [
                {
                    "uid": node.uid,
                    "entity_type": node.entity_type,
                    "label": node.label,
                    "properties": node.properties,
                }
                for node in self.nodes.values()
            ],
            "relationships": [
                {
                    "source": edge.source,
                    "target": edge.target,
                    "type": edge.rel_type,
                    "properties": edge.properties,
                }
                for edge in self.edges
            ],
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    def export_graphml(self, path: Path) -> None:
        g = self.to_networkx()
        nx.write_graphml(g, path)

    def export_png(self, path: Path) -> None:
        g = self.to_networkx()
        plt.figure(figsize=(18, 12))
        pos = nx.spring_layout(g, seed=42, k=1.2)
        label_groups = {}
        for node, data in g.nodes(data=True):
            label_groups.setdefault(data["label"], []).append(node)

        for label, nodes in label_groups.items():
            nx.draw_networkx_nodes(
                g,
                pos,
                nodelist=nodes,
                node_size=800,
                alpha=0.85,
                label=label,
                node_color=NODE_COLORS_BY_LABEL.get(label),
            )

        nx.draw_networkx_edges(g, pos, arrows=True, alpha=0.35)
        short_labels = {}
        for node, data in g.nodes(data=True):
            entity_type = data["entity_type"]
            id_key = KG_SCHEMA["nodes"][entity_type]["id_key"]
            short_labels[node] = data.get(safe_attr_name(id_key), node)
        nx.draw_networkx_labels(g, pos, labels=short_labels, font_size=7)

        plt.title("Passive Prosthetic Finger Knowledge Graph")
        plt.legend(fontsize=8)
        plt.axis("off")
        plt.tight_layout()
        plt.savefig(path, dpi=220)
        plt.close()


class SpreadsheetToKG:
    def __init__(self, design_path: str, manufacturing_path: str, testing_path: str, artifacts_folder: str) -> None:
        self.design_path = resolve_path(design_path)
        self.manufacturing_path = resolve_path(manufacturing_path)
        self.testing_path = resolve_path(testing_path)
        self.artifacts_folder = resolve_path(artifacts_folder)
        self.graph = LocalKnowledgeGraph()
        self.uid_by_ids: Dict[str, str] = {}
        self.p_to_pr: Dict[str, str] = {}
        self.manufactured_to_design_ids: Dict[str, List[str]] = {}

    def build(self) -> LocalKnowledgeGraph:
        requirements_df = pd.read_excel(self.design_path, sheet_name="L1_Requirements").fillna("")
        design_features_df = pd.read_excel(self.design_path, sheet_name="L2_DesignFeatures").fillna("")
        print_jobs_df = pd.read_excel(self.manufacturing_path, sheet_name="L3_PrintJobs").fillna("")
        machine_data_df = pd.read_excel(self.manufacturing_path, sheet_name="L4_MachineData").fillna("")
        test_df = pd.read_excel(self.testing_path, sheet_name="L5_Outcomes").fillna("")
        self._load_design(requirements_df, design_features_df)
        self._load_manufacturing(print_jobs_df, machine_data_df)
        self._load_testing(test_df)
        self._load_artifacts()
        return self.graph

    def _register_node(self, entity_type: str, properties: Dict[str, str]) -> str:
        uid = self.graph.upsert_node(entity_type, properties)
        id_key = KG_SCHEMA["nodes"][entity_type]["id_key"]
        self.uid_by_ids[properties[id_key]] = uid
        return uid

    def _load_design(self, requirements_df: pd.DataFrame, design_features_df: pd.DataFrame) -> None:
        req_aliases = {"R_ID": ["requirement_id", "requirement id", "r_id"]}
        df_aliases = {
            "DF_ID": ["design_feature_id", "design feature id", "df_id"],
            "tolerances_for_printing": ["tolerance_for_printing", "tolerances for printing"],
        }
        req_id_col = first_matching_column(requirements_df, "R_ID", "Requirement-ID", "Requirement_ID", "Requirement ID")
        for _, row in requirements_df.iterrows():
            if not req_id_col:
                break
            req_id = normalise_entity_id(row.get(req_id_col))
            if not req_id:
                continue
            props = row_to_allowed_properties(row, KG_SCHEMA["nodes"]["Requirement"]["properties"], req_aliases)
            props["R_ID"] = req_id
            self._register_node("Requirement", props)

        df_id_col = first_matching_column(design_features_df, "DF_ID", "Design Feature-ID", "DesignFeature_ID", "Design Feature ID")
        req_link_col = first_matching_column(design_features_df, "ADDRESSES_R", "Requirement_ID", "Requirement IDs", "Requirement-ID", "R_IDs", "Requirement IDs addressed")
        iter_col = first_matching_column(design_features_df, "ITERATION_OF", "Iteration Of", "iteration_of")
        iter_reason_col = first_matching_column(design_features_df, "iteration_rationale", "Iteration Rationale")
        manufactured_col = first_matching_column(design_features_df, "MANUFACTURED_ID", "Manufactured_ID", "Manufactured ID", "PR_ID", "Prototype ID")

        for _, row in design_features_df.iterrows():
            if not df_id_col:
                break
            df_id = normalise_entity_id(row.get(df_id_col))
            if not df_id:
                continue
            props = row_to_allowed_properties(row, KG_SCHEMA["nodes"]["DesignFeature"]["properties"], df_aliases)
            props["DF_ID"] = df_id
            df_uid = self._register_node("DesignFeature", props)

            if manufactured_col:
                for manufactured_raw in split_multi_ids(row.get(manufactured_col)):
                    manufactured_id = normalise_entity_id(manufactured_raw)
                    if manufactured_id:
                        self.manufactured_to_design_ids.setdefault(manufactured_id, []).append(df_id)

            if req_link_col:
                for rid_raw in split_multi_ids(row.get(req_link_col)):
                    rid = normalise_entity_id(rid_raw)
                    if rid and rid in self.uid_by_ids:
                        self.graph.add_edge(df_uid, self.uid_by_ids[rid], "ADDRESSES_R")
                        self.graph.add_edge(self.uid_by_ids[rid], df_uid, "ADDRESSED_BY")

            if iter_col:
                parent_df_id = normalise_entity_id(row.get(iter_col))
                if parent_df_id and parent_df_id in self.uid_by_ids:
                    rel_props = {}
                    if iter_reason_col:
                        reason = clean_scalar(row.get(iter_reason_col))
                        if reason:
                            rel_props["iteration_rationale"] = reason
                    self.graph.add_edge(df_uid, self.uid_by_ids[parent_df_id], "ITERATION_OF", rel_props)

    def _load_manufacturing(self, print_jobs_df: pd.DataFrame, machine_data_df: pd.DataFrame) -> None:
        p_aliases = {"P_ID": ["print_job_id", "print job id", "p_id"]}
        md_aliases = {
            "MD_ID": ["machine_data_id", "machine data id", "md_id"],
            "print_duration": ["print_duration_(s)", "print_duration_s"],
        }
        p_id_col = first_matching_column(print_jobs_df, "P_ID", "Print Job-ID", "PrintJob_ID", "Print Job ID")
        pr_col = first_matching_column(print_jobs_df, "PR_ID", "Prototype-ID", "Prototype ID")
        design_number_col = first_matching_column(print_jobs_df, "Design_number", "Design Number", "MANUFACTURED_ID")

        for _, row in print_jobs_df.iterrows():
            p_id = normalise_entity_id(row.get(p_id_col)) if p_id_col else None
            if not p_id:
                continue
            p_props = row_to_allowed_properties(row, KG_SCHEMA["nodes"]["PrintJob"]["properties"], p_aliases)
            p_props["P_ID"] = p_id
            p_uid = self._register_node("PrintJob", p_props)

            pr_id = normalise_entity_id(row.get(pr_col)) if pr_col else None
            if pr_id:
                pr_uid = self.uid_by_ids.get(pr_id)
                if not pr_uid:
                    pr_uid = self._register_node("Prototype", {"PR_ID": pr_id})
                self.graph.add_edge(p_uid, pr_uid, "PART_OF")
                self.p_to_pr[p_id] = pr_id

            design_number = clean_scalar(row.get(design_number_col)) if design_number_col else None
            if design_number:
                manufactured_id = prototype_id_from_design_number(design_number)
                for df_id in self.manufactured_to_design_ids.get(manufactured_id, []):
                    df_uid = self.uid_by_ids.get(df_id)
                    if df_uid:
                        self.graph.add_edge(df_uid, p_uid, "MANUFACTURED_IN")

        md_id_col = first_matching_column(machine_data_df, "MD_ID", "Machine Data-ID", "MachineData_ID", "Machine Data ID")
        md_p_col = first_matching_column(machine_data_df, "P_ID", "Print Job-ID", "PrintJob_ID", "Print Job ID")

        for _, row in machine_data_df.iterrows():
            md_id = normalise_entity_id(row.get(md_id_col)) if md_id_col else None
            if not md_id:
                continue
            md_props = row_to_allowed_properties(row, KG_SCHEMA["nodes"]["MachineData"]["properties"], md_aliases)
            md_props["MD_ID"] = md_id
            md_uid = self._register_node("MachineData", md_props)
            p_id = normalise_entity_id(row.get(md_p_col)) if md_p_col else None
            if p_id and p_id in self.uid_by_ids:
                self.graph.add_edge(self.uid_by_ids[p_id], md_uid, "HAS_DATA")

    def _load_testing(self, df: pd.DataFrame) -> None:
        o_aliases = {"O_ID": ["outcome_id", "outcome id", "o_id"]}
        o_id_col = first_matching_column(df, "O_ID", "Outcome-ID", "Outcome_ID", "Outcome ID")
        req_col = first_matching_column(df, "R_ID", "Requirement-ID", "Requirement ID", "Requirement_ID")
        pr_col = first_matching_column(df, "PR_ID", "Prototype-ID", "Prototype ID")
        p_col = first_matching_column(df, "P_ID", "Print Job-ID", "Print Job ID")

        for _, row in df.iterrows():
            o_id = normalise_entity_id(row.get(o_id_col)) if o_id_col else None
            if o_id:
                o_props = row_to_allowed_properties(row, KG_SCHEMA["nodes"]["Outcome"]["properties"], o_aliases)
                o_props["O_ID"] = o_id
                o_uid = self._register_node("Outcome", o_props)

                if req_col:
                    for rid_raw in split_multi_ids(row.get(req_col)):
                        rid = normalise_entity_id(rid_raw)
                        if rid in self.uid_by_ids:
                            self.graph.add_edge(o_uid, self.uid_by_ids[rid], "MEASURES_REQUIREMENT")

                pr_id = normalise_entity_id(row.get(pr_col)) if pr_col else None
                p_id = normalise_entity_id(row.get(p_col)) if p_col else None
                if not pr_id and p_id and p_id in self.p_to_pr:
                    pr_id = self.p_to_pr[p_id]
                if pr_id and pr_id.startswith("P_"):
                    p_id = pr_id
                    pr_id = self.p_to_pr.get(p_id)
                if pr_id:
                    pr_uid = self.uid_by_ids.get(pr_id)
                    if not pr_uid:
                        pr_uid = self._register_node("Prototype", {"PR_ID": pr_id})
                    self.graph.add_edge(pr_uid, o_uid, "PRODUCED_OUTCOME")

    def _load_artifacts(self) -> None:
        if not self.artifacts_folder.exists() or not self.artifacts_folder.is_dir():
            return
        artifact_rows = []
        for idx, file_path in enumerate(sorted(self.artifacts_folder.rglob("*"))):
            if not file_path.is_file():
                continue
            filename = file_path.name
            linked_ids = self._extract_ids_from_filename(filename)
            if not linked_ids:
                continue
            a_id = f"A_{idx+1:04d}"
            props = {
                "A_ID": a_id,
                "filename": filename,
                "filepath": str(file_path.as_posix()),
                "filetype": file_path.suffix.lower().lstrip("."),
                "linked_ids": ", ".join(linked_ids),
            }
            a_uid = self._register_node("Artifact", props)
            artifact_rows.append(props)
            for entity_id in linked_ids:
                target_uid = self.uid_by_ids.get(entity_id)
                if target_uid:
                    self.graph.add_edge(target_uid, a_uid, "EVIDENCED_BY")
        OUTPUT_ARTIFACT_INDEX.parent.mkdir(parents=True, exist_ok=True)
        Path(OUTPUT_ARTIFACT_INDEX).write_text(json.dumps(artifact_rows, indent=2), encoding="utf-8")

    @staticmethod
    def _extract_ids_from_filename(filename: str) -> List[str]:
        pattern = r"(?<![A-Za-z0-9])(?:PR|DF|MD|R|P|O)_[A-Za-z0-9]+(?![A-Za-z0-9])"
        ids = [normalise_entity_id(match) for match in re.findall(pattern, filename, flags=re.IGNORECASE)]
        return [entity_id for entity_id in dict.fromkeys(ids) if entity_id]


class CypherLiteError(Exception):
    pass


class CypherLiteEngine:
    WRITE_KEYWORDS = {"CREATE", "MERGE", "DELETE", "SET", "REMOVE", "DROP", "LOAD", "CALL", "FOREACH"}

    def __init__(self, graph: LocalKnowledgeGraph) -> None:
        self.graph = graph

    def validate_read_only(self, cypher: str) -> None:
        upper = cypher.upper()
        for keyword in self.WRITE_KEYWORDS:
            if re.search(rf"\b{keyword}\b", upper):
                raise CypherLiteError(f"Disallowed write keyword detected: {keyword}")

    def execute(self, cypher: str) -> List[Dict[str, Any]]:
        self.validate_read_only(cypher)
        query = " ".join(cypher.replace("\n", " ").split())
        match_clause = self._extract_clause(query, "MATCH", ["WHERE", "RETURN", "LIMIT"])
        return_clause = self._extract_clause(query, "RETURN", ["LIMIT"])
        where_clause = self._extract_clause(query, "WHERE", ["RETURN", "LIMIT"])
        limit_clause = self._extract_clause(query, "LIMIT", [])
        if not match_clause or not return_clause:
            raise CypherLiteError("Query must include MATCH and RETURN.")
        bindings = self._evaluate_match(match_clause)
        if where_clause:
            bindings = [b for b in bindings if self._evaluate_where(where_clause, b)]
        rows = [self._project_return(return_clause, b) for b in bindings]
        if limit_clause:
            rows = rows[: int(limit_clause.strip())]
        return rows

    @staticmethod
    def _extract_clause(query: str, start_keyword: str, next_keywords: List[str]) -> str:
        match = re.search(rf"\b{start_keyword}\b", query, flags=re.IGNORECASE)
        if not match:
            return ""
        start = match.end()
        end = len(query)
        for kw in next_keywords:
            m2 = re.search(rf"\b{kw}\b", query[start:], flags=re.IGNORECASE)
            if m2:
                end = min(end, start + m2.start())
        return query[start:end].strip()

    def _evaluate_match(self, clause: str) -> List[Dict[str, Any]]:
        patterns = self._split_top_level(clause, ",")
        bindings = [{}]
        for pattern in patterns:
            parsed = self._parse_path_pattern(pattern.strip())
            bindings = self._join_pattern(bindings, parsed)
        return bindings

    @staticmethod
    def _split_top_level(text: str, delimiter: str) -> List[str]:
        items = []
        depth = 0
        current = []
        for ch in text:
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                depth -= 1
            if ch == delimiter and depth == 0:
                items.append("".join(current).strip())
                current = []
            else:
                current.append(ch)
        if current:
            items.append("".join(current).strip())
        return items

    def _parse_node(self, text: str) -> Dict[str, Any]:
        m = re.match(r"\(\s*([A-Za-z][A-Za-z0-9_]*)?\s*(?::\s*([A-Za-z][A-Za-z0-9_]*))?\s*(\{.*\})?\s*\)$", text)
        if not m:
            raise CypherLiteError(f"Unsupported node pattern: {text}")
        alias, label, props_text = m.groups()
        props = self._parse_props(props_text) if props_text else {}
        return {"alias": alias, "label": label, "props": props}

    def _parse_props(self, text: str) -> Dict[str, str]:
        inner = text.strip()[1:-1].strip()
        if not inner:
            return {}
        parts = self._split_top_level(inner, ",")
        out = {}
        for part in parts:
            m = re.match(r"\s*([A-Za-z0-9_()%-]+)\s*:\s*'([^']*)'\s*$", part)
            if not m:
                raise CypherLiteError(f"Unsupported property map segment: {part}")
            out[m.group(1)] = m.group(2)
        return out

    def _parse_path_pattern(self, text: str) -> List[Dict[str, Any]]:
        pieces = []
        i = 0
        while i < len(text):
            if text[i] == "(":
                end = self._find_matching(text, i, "(", ")")
                pieces.append({"type": "node", **self._parse_node(text[i:end+1])})
                i = end + 1
            elif text[i] == "-":
                m = re.match(r"-\s*\[:\s*([A-Za-z_][A-Za-z0-9_]*)\s*\]\s*->", text[i:])
                if not m:
                    raise CypherLiteError(f"Unsupported relationship pattern near: {text[i:]}")
                pieces.append({"type": "rel", "rel_type": m.group(1), "direction": "out"})
                i += m.end()
            elif text[i].isspace():
                i += 1
            else:
                raise CypherLiteError(f"Unsupported MATCH syntax near: {text[i:]}")
        return pieces

    @staticmethod
    def _find_matching(text: str, start: int, open_ch: str, close_ch: str) -> int:
        depth = 0
        for i in range(start, len(text)):
            if text[i] == open_ch:
                depth += 1
            elif text[i] == close_ch:
                depth -= 1
                if depth == 0:
                    return i
        raise CypherLiteError("Unbalanced brackets.")

    def _join_pattern(self, bindings: List[Dict[str, Any]], pattern: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if len(pattern) == 1 and pattern[0]["type"] == "node":
            return self._expand_node(bindings, pattern[0])
        out_bindings = []
        for binding in bindings:
            partials = [binding]
            idx = 0
            while idx < len(pattern):
                node_part = pattern[idx]
                if idx == 0:
                    partials = self._expand_node(partials, node_part)
                    idx += 1
                else:
                    rel_part = pattern[idx - 1]
                    prev_alias = pattern[idx - 2]["alias"]
                    partials = self._expand_from_previous(partials, prev_alias, rel_part, node_part)
                    idx += 1
                if idx < len(pattern) and pattern[idx]["type"] == "rel":
                    idx += 1
            out_bindings.extend(partials)
        return out_bindings

    def _expand_node(self, bindings: List[Dict[str, Any]], node_part: Dict[str, Any]) -> List[Dict[str, Any]]:
        candidates = [n for n in self.graph.nodes.values() if self._node_matches(n, node_part["label"], node_part["props"])]
        alias = node_part["alias"]
        out = []
        for binding in bindings:
            for node in candidates:
                if alias and alias in binding and binding[alias].uid != node.uid:
                    continue
                new_binding = dict(binding)
                if alias:
                    new_binding[alias] = node
                out.append(new_binding)
        return out

    def _expand_from_previous(self, bindings: List[Dict[str, Any]], prev_alias: str, rel_part: Dict[str, Any], node_part: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = []
        alias = node_part["alias"]
        for binding in bindings:
            if prev_alias not in binding:
                continue
            prev_node = binding[prev_alias]
            for edge in self.graph.edges:
                if edge.source != prev_node.uid or edge.rel_type != rel_part["rel_type"]:
                    continue
                candidate = self.graph.nodes.get(edge.target)
                if candidate is None:
                    continue
                if not self._node_matches(candidate, node_part["label"], node_part["props"]):
                    continue
                if alias and alias in binding and binding[alias].uid != candidate.uid:
                    continue
                new_binding = dict(binding)
                if alias:
                    new_binding[alias] = candidate
                out.append(new_binding)
        return out

    @staticmethod
    def _node_matches(node: LocalNode, label: Optional[str], props: Dict[str, str]) -> bool:
        if label and node.label != label:
            return False
        for k, v in props.items():
            if str(node.properties.get(k, "")) != v:
                return False
        return True

    def _evaluate_where(self, clause: str, binding: Dict[str, Any]) -> bool:
        conditions = re.split(r"\s+AND\s+", clause, flags=re.IGNORECASE)
        return all(self._evaluate_condition(cond.strip(), binding) for cond in conditions if cond.strip())

    def _evaluate_condition(self, cond: str, binding: Dict[str, Any]) -> bool:
        m_eq = re.match(r"([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z0-9_()%-]+)\s*=\s*'([^']*)'$", cond)
        if m_eq:
            alias, prop, value = m_eq.groups()
            return str(binding[alias].properties.get(prop)) == value
        m_contains = re.match(r"([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z0-9_()%-]+)\s+CONTAINS\s+'([^']*)'$", cond, flags=re.IGNORECASE)
        if m_contains:
            alias, prop, value = m_contains.groups()
            return value in str(binding[alias].properties.get(prop) or "")
        m_starts = re.match(r"([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z0-9_()%-]+)\s+STARTS\s+WITH\s+'([^']*)'$", cond, flags=re.IGNORECASE)
        if m_starts:
            alias, prop, value = m_starts.groups()
            return str(binding[alias].properties.get(prop) or "").startswith(value)
        m_in = re.match(r"([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z0-9_()%-]+)\s+IN\s+\[(.*)\]$", cond, flags=re.IGNORECASE)
        if m_in:
            alias, prop, raw_list = m_in.groups()
            allowed = [s.strip().strip("'") for s in self._split_top_level(raw_list, ",")]
            return str(binding[alias].properties.get(prop)) in allowed
        raise CypherLiteError(f"Unsupported WHERE condition: {cond}")

    def _project_return(self, clause: str, binding: Dict[str, Any]) -> Dict[str, Any]:
        items = self._split_top_level(clause, ",")
        row = {}
        for item in items:
            m = re.match(r"([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z0-9_()%-]+)(?:\s+AS\s+([A-Za-z][A-Za-z0-9_]*))?$", item.strip(), flags=re.IGNORECASE)
            if not m:
                raise CypherLiteError(f"Unsupported RETURN item: {item}")
            alias, prop, alias_name = m.groups()
            row[alias_name or f"{alias}.{prop}"] = binding[alias].properties.get(prop)
        return row


class OpenAIKGInterface:
    def __init__(self, graph: LocalKnowledgeGraph, model: str = DEFAULT_OPENAI_MODEL) -> None:
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set.")
        self.client = OpenAI(api_key=api_key)
        self.graph = graph
        self.engine = CypherLiteEngine(graph)
        self.model = model
        # Load the domain-specific reasoning instructions once per interface.
        self.skill_text = load_skill_text()

    def ask(self, natural_language_query: str) -> Dict[str, Any]:
        query_mode = classify_query_mode(natural_language_query)
        cypher = self._nl_to_cypher(natural_language_query, query_mode)
        rows = self.engine.execute(cypher)
        linked_artifacts = self._collect_linked_artifacts(rows)
        explanation = self._rows_to_explanation(natural_language_query, query_mode, cypher, rows, linked_artifacts)
        result = {
            "question": natural_language_query,
            "query_mode": query_mode,
            "model": self.model,
            "cypher": cypher,
            "row_count": len(rows),
            "rows": rows,
            "linked_artifacts": linked_artifacts,
            "explanation": explanation,
        }
        Path(OUTPUT_QUERY_RESULT_JSON).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        return result

    @staticmethod
    def _explanation_keys_for_mode(mode: str) -> List[str]:
        mode_keys = {
            "backward_diagnosis": [
                "query_mode",
                "anchor_entity",
                "level_5_outcomes",
                "level_4_process_data",
                "level_3_manufacturing_process",
                "level_2_design_intent",
                "level_1_requirements",
                "explanation_chain",
                "most_likely_cause",
                "contributing_factors",
                "recommended_next_action",
                "confidence",
                "uncertainty",
                "missing_levels",
                "linked_artifacts",
            ],
            "forward_prediction": [
                "query_mode",
                "anchor_entity",
                "level_1_requirements",
                "level_2_design_intent",
                "level_3_manufacturing_process",
                "level_4_process_data",
                "historical_level_5_outcomes",
                "predicted_risks",
                "rationale_chain",
                "recommended_next_action",
                "confidence",
                "uncertainty",
                "missing_levels",
                "linked_artifacts",
            ],
            "multi_hop_reasoning": [
                "query_mode",
                "anchor_entity",
                "retrieved_path_summary",
                "level_1_requirements",
                "level_2_design_intent",
                "level_3_manufacturing_process",
                "level_4_process_data",
                "level_5_outcomes",
                "key_links",
                "explanation",
                "recommended_next_action",
                "confidence",
                "uncertainty",
                "missing_levels",
                "linked_artifacts",
            ],
            "simple_retrieval": [
                "query_mode",
                "anchor_entity",
                "answer",
                "supporting_rows",
                "confidence",
                "uncertainty",
            ],
        }
        return mode_keys.get(mode, mode_keys["simple_retrieval"])

    def _artifacts_by_entity_id(self) -> Dict[str, List[Dict[str, Any]]]:
        artifact_map: Dict[str, List[Dict[str, Any]]] = {}
        for edge in self.graph.edges:
            if edge.rel_type != "EVIDENCED_BY":
                continue
            source_node = self.graph.nodes.get(edge.source)
            artifact_node = self.graph.nodes.get(edge.target)
            if source_node is None or artifact_node is None:
                continue
            source_cfg = KG_SCHEMA["nodes"].get(source_node.entity_type)
            if source_cfg is None:
                continue
            source_id = source_node.properties.get(source_cfg["id_key"])
            if not source_id:
                continue
            artifact_entry = {
                "entity_id": source_id,
                "entity_type": source_node.entity_type,
                "artifact_id": artifact_node.properties.get("A_ID"),
                "filename": artifact_node.properties.get("filename"),
                "filepath": artifact_node.properties.get("filepath"),
                "filetype": artifact_node.properties.get("filetype"),
            }
            artifact_map.setdefault(source_id, []).append(artifact_entry)
        return artifact_map

    def _collect_linked_artifacts(self, rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        artifact_map = self._artifacts_by_entity_id()
        entity_ids: List[str] = []
        for row in rows:
            for value in row.values():
                if value is None:
                    continue
                matches = re.findall(r"\b(?:R|DF|P|PR|MD|O)_[A-Za-z0-9]+\b", str(value), flags=re.IGNORECASE)
                for match in matches:
                    entity_id = normalise_entity_id(match)
                    if entity_id:
                        entity_ids.append(entity_id)

        linked_artifacts: List[Dict[str, Any]] = []
        seen_keys = set()
        for entity_id in dict.fromkeys(entity_ids):
            for artifact in artifact_map.get(entity_id, []):
                unique_key = (artifact["entity_id"], artifact["artifact_id"])
                if unique_key in seen_keys:
                    continue
                seen_keys.add(unique_key)
                linked_artifacts.append(artifact)
        return linked_artifacts

    def _nl_to_cypher(self, question: str, mode: str) -> str:
        schema_lines = []
        for entity, cfg in KG_SCHEMA["nodes"].items():
            schema_lines.append(f"- {entity}: label={cfg['label']}, id_key={cfg['id_key']}, properties={cfg['properties']}")
        for rel, cfg in KG_SCHEMA["relationships"].items():
            schema_lines.append(f"- {rel}: from={cfg['from']}, to={cfg['to']}, properties={cfg['properties']}")
        skill_text = self.skill_text or "No external SKILL.md instructions were loaded."
        prompt = f"""
You are translating a natural-language engineering question into a STRICT READ-ONLY Cypher query
for a LOCAL Python Cypher-lite engine.

IMPORTANT:
- Output only a JSON object with one key: "cypher"
- The query must use ONLY this schema
- Use only MATCH / WHERE / RETURN / LIMIT
- No CREATE, MERGE, SET, DELETE, REMOVE, CALL, LOAD, FOREACH, WITH, ORDER BY, OPTIONAL MATCH, UNWIND
- Use only these WHERE operators: =, IN, CONTAINS, STARTS WITH
- Use only simple path patterns with outgoing edges
- Reuse aliases across comma-separated MATCH patterns when you need multi-hop joins
- Keep the query compact and deterministic
- Always include LIMIT 80 unless a smaller sensible limit is better
- Output JSON only. Do not add markdown or prose.

Detected query mode:
{mode}

Retrieval policy for this query:
- Treat Prototype as the anchor connecting print jobs and outcomes
- If a full-chain query is not possible for the anchor, retrieve the broadest reachable subset that remains valid for this engine
- Keep the query read-only and compatible with the local CypherLite executor

Schema:
{"\n".join(schema_lines)}

External Machine-Thinking Skill:
{skill_text}

Examples:
Question: Why did prototype PR_002 fail?
{{"cypher":"MATCH (p:L3Data)-[:PART_OF]->(pr:ProstheticFingerPrototype {{PR_ID:'PR_002'}}), (p)-[:HAS_DATA]->(md:L4Data), (pr)-[:PRODUCED_OUTCOME]->(o:L5Data), (df:L2Data)-[:MANUFACTURED_IN]->(p), (df)-[:ADDRESSES_R]->(r:L1Data) RETURN pr.PR_ID AS prototype_id, p.P_ID AS print_job_id, md.MD_ID AS machine_data_id, md.signal AS machine_signal, md.value AS machine_value, o.O_ID AS outcome_id, o.pass_fail AS pass_fail, o.failure_mode AS failure_mode, o.failure_location AS failure_location, o.observations AS observations, df.DF_ID AS design_feature_id, df.name AS design_feature_name, r.R_ID AS requirement_id, r.requirement AS requirement LIMIT 100"}}

Question: Which print jobs belong to prototype PR_003?
{{"cypher":"MATCH (p:L3Data)-[:PART_OF]->(pr:ProstheticFingerPrototype {{PR_ID:'PR_003'}}) RETURN p.P_ID AS print_job_id, p.printer AS printer, p.date_prepared AS date_prepared LIMIT 100"}}

Question: Which requirements does design feature DF_010 address?
{{"cypher":"MATCH (df:L2Data {{DF_ID:'DF_010'}})-[:ADDRESSES_R]->(r:L1Data) RETURN r.R_ID AS requirement_id, r.requirement AS requirement, r.metric AS metric, r.target AS target LIMIT 100"}}

Question: Which machine data is associated with outcomes that failed?
{{"cypher":"MATCH (p:L3Data)-[:PART_OF]->(pr:ProstheticFingerPrototype), (pr)-[:PRODUCED_OUTCOME]->(o:L5Data), (p)-[:HAS_DATA]->(md:L4Data), (df:L2Data)-[:MANUFACTURED_IN]->(p), (df)-[:ADDRESSES_R]->(r:L1Data) WHERE o.pass_fail = 'fail' RETURN pr.PR_ID AS prototype_id, p.P_ID AS print_job_id, o.O_ID AS outcome_id, o.failure_mode AS failure_mode, md.MD_ID AS machine_data_id, md.signal AS machine_signal, md.value AS machine_value, df.DF_ID AS design_feature_id, r.R_ID AS requirement_id LIMIT 100"}}

User question:
{question}
"""
        resp = self.client.responses.create(model=self.model, input=prompt)
        text = resp.output_text.strip()
        data = json.loads(text)
        cypher = data["cypher"].strip()
        self.engine.validate_read_only(cypher)
        return cypher

    def _rows_to_explanation(
        self,
        question: str,
        mode: str,
        cypher: str,
        rows: List[Dict[str, Any]],
        linked_artifacts: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        rows_small = rows[:MAX_ROWS_FOR_EXPLANATION]
        expected_keys = self._explanation_keys_for_mode(mode)
        skill_text = self.skill_text or "No external SKILL.md instructions were loaded."
        prompt = f"""
You are writing an engineering explanation for a body-driven prosthetic finger.
Use ONLY the retrieved rows below.
If the evidence is insufficient, say so explicitly.
Return JSON only. Do not add markdown code fences or prose outside the JSON object.

Detected query mode:
{mode}

Required JSON keys for this mode:
{json.dumps(expected_keys, indent=2)}

Explanation rules:
- Ground every conclusion in the retrieved rows only
- If a level from the five-level chain was not retrieved, explicitly list it in `missing_levels`
- For backward_diagnosis, trace from Level 5 backward through Levels 4, 3, 2, and 1 whenever evidence exists
- For forward_prediction, use Levels 1-4 plus historical Level 5 outcomes only if those rows were retrieved
- Use the linked artifact evidence below when building the explanation chain
- If no artifact evidence is listed below, say so in `linked_artifacts`
- Keep confidence qualitative and evidence-based

Question:
{question}

Executed Cypher:
{cypher}

External Machine-Thinking Skill:
{skill_text}

Retrieved rows:
{json.dumps(rows_small, indent=2, ensure_ascii=False)}

Linked artifact evidence:
{json.dumps(linked_artifacts, indent=2, ensure_ascii=False)}
"""
        resp = self.client.responses.create(model=self.model, input=prompt)
        text = resp.output_text.strip()
        try:
            explanation = json.loads(text)
            if "linked_artifacts" in explanation and not explanation["linked_artifacts"]:
                explanation["linked_artifacts"] = linked_artifacts
            return explanation
        except Exception:
            fallback: Dict[str, Any] = {key: "" for key in expected_keys}
            fallback["query_mode"] = mode
            fallback["confidence"] = "unknown"
            fallback["uncertainty"] = "Model returned non-JSON text."
            if "answer" in fallback:
                fallback["answer"] = text
            if "explanation" in fallback:
                fallback["explanation"] = text
            if "explanation_chain" in fallback:
                fallback["explanation_chain"] = text
            if "supporting_rows" in fallback:
                fallback["supporting_rows"] = rows_small
            if "missing_levels" in fallback:
                fallback["missing_levels"] = []
            if "linked_artifacts" in fallback:
                fallback["linked_artifacts"] = linked_artifacts
            if "contributing_factors" in fallback:
                fallback["contributing_factors"] = []
            if "predicted_risks" in fallback:
                fallback["predicted_risks"] = []
            if "key_links" in fallback:
                fallback["key_links"] = []
            return fallback


def build_graph_only() -> LocalKnowledgeGraph:
    OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    builder = SpreadsheetToKG(
        design_path=DESIGN_DATABASE_PATH,
        manufacturing_path=MANUFACTURING_DATABASE_PATH,
        testing_path=TESTING_DATABASE_PATH,
        artifacts_folder=ARTIFACTS_FOLDER,
    )
    graph = builder.build()
    graph.export_json(Path(OUTPUT_JSON))
    graph.export_png(Path(OUTPUT_PNG))
    return graph


def run_query(graph: LocalKnowledgeGraph, query: str, model: str) -> Dict[str, Any]:
    interface = OpenAIKGInterface(graph=graph, model=model)
    return interface.ask(query)


def print_query_result(result: Dict[str, Any]) -> None:
    print("\n=== QUESTION ===")
    print(result["question"])
    print("\n=== GENERATED CYPHER ===")
    print(result["cypher"])
    print(f"\n=== RETRIEVED ROWS ({result['row_count']}) ===")
    print(json.dumps(result["rows"], indent=2, ensure_ascii=False))
    print("\n=== EXPLANATION ===")
    print(json.dumps(result["explanation"], indent=2, ensure_ascii=False))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Passive prosthetic finger machine-thinking pipeline (local graph version).")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("build", help="Build/update the local knowledge graph and export JSON, PNG.")
    query_parser = sub.add_parser("query", help="Build/update the graph, then run a natural-language question.")
    query_parser.add_argument("question", help="Natural-language question to ask")
    query_parser.add_argument("--model", default=DEFAULT_OPENAI_MODEL, help="OpenAI model name")
    cypher_parser = sub.add_parser("cypher", help="Build/update the graph, then run a direct Cypher-lite query locally.")
    cypher_parser.add_argument("cypher", help="Read-only Cypher-lite query")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.command == "build":
        graph = build_graph_only()
        print(f"Graph updated. Nodes={len(graph.nodes)} Edges={len(graph.edges)}")
        print(f"Exports: {OUTPUT_JSON}, {OUTPUT_PNG}")
        return
    if args.command == "query":
        graph = build_graph_only()
        result = run_query(graph, args.question, args.model)
        print_query_result(result)
        return
    if args.command == "cypher":
        graph = build_graph_only()
        engine = CypherLiteEngine(graph)
        rows = engine.execute(args.cypher)
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return

    graph = build_graph_only()
    print(f"Graph updated. Nodes={len(graph.nodes)} Edges={len(graph.edges)}")
    print(f"Exports: {OUTPUT_JSON}, {OUTPUT_PNG}")
    if NATURAL_LANGUAGE_QUERY is None:
        print("No natural-language query set. Build/update only completed.")
        return
    result = run_query(graph, NATURAL_LANGUAGE_QUERY, DEFAULT_OPENAI_MODEL)
    print_query_result(result)


if __name__ == "__main__":
    main()
