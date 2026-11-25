"""CAIE demo — watch an IDS alert become a role-specific explanation, live.

The three tiers of the ablation, computed on demand rather than looked up:

  TIER A  RandomForest prediction + confidence          (what an operator gets today)
  TIER B  + SHAP attributions over the flow features    (XAI, but ungrounded)
  TIER C  + graph-retrieved context, per persona        (the full system)

Run:  conda run -n xai streamlit run app.py

Honest note about the paste box: a tier-A alert is four lines and does NOT contain the
79 flow features SHAP needs, so a pasted alert is RESOLVED to its underlying flow rather
than analysed directly. The app says so on screen — a demo that quietly implied otherwise
would be misrepresenting what the pipeline does.
"""
from __future__ import annotations

import asyncio, json, re, sys, time
from pathlib import Path

import joblib
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from caie import PERSONA_LABEL                                            # noqa: E402
from caie.contextualizer.retrieve import evidence_block, resolve_device   # noqa: E402
from caie.schemas.anomaly_event import AnomalyEvent                       # noqa: E402
from caie.xai.explain import top_attributions                             # noqa: E402

SCEN = ROOT / "experiments" / "scenarios"
PERSONAS = ["operator", "data_scientist", "regulator"]
MODELS = {                       # label -> (backend, model id)
    "gpt-5.5  (ceiling)":            ("openai", "openai/gpt-5.5"),
    # the two open-weight models added to the sweep in November (D50); same OpenRouter
    # ids as experiments/results/*/manifest.json, so the dashboard matches the scored runs
    "qwen3.8-27b  (open, 2026)":     ("openai", "qwen/qwen3.8-27b"),
    "deepseek-v4.1-flash  (open, 2026)": ("openai", "deepseek/deepseek-v4.1-flash-1017"),
    "qwen3-235b  (open, large)":     ("openai", "qwen/qwen3-235b-a22b-2507"),
    "llama-3.3-70b  (open)":         ("openai", "meta-llama/llama-3.3-70b-instruct"),
    "qwen3-32b  (open)":             ("openai", "qwen/qwen3-32b"),
    "llama3.1:8b  (runs locally)":   ("ollama", "llama3.1:8b"),
}

st.set_page_config(page_title="CAIE demo", page_icon="⚡", layout="wide")


@st.cache_resource(show_spinner="loading IDS model…")
def load_model():
    m = joblib.load(ROOT / "models" / "ids_rf.joblib")
    feats = json.loads((ROOT / "models" / "feature_list.json").read_text())
    return m, feats


@st.cache_resource
def event_loop():
    """One event loop for the app's lifetime. LightRAG's storages are bound to the loop
    they were loaded in, so a fresh asyncio.run() per call made every retrieval after the
    first return nothing: only the first persona got graph context. The experiment
    pipeline (tiers.py) was never affected; it runs everything inside one loop."""
    return asyncio.new_event_loop()


@st.cache_resource(show_spinner="loading knowledge graph…")
def load_rag():
    from caie.contextualizer.rag import build_rag
    return event_loop().run_until_complete(build_rag())


@st.cache_resource(show_spinner="loading the knowledge graph…")
def load_graph_index():
    """Source document of every graph node and edge, and of every text chunk.

    The context block LightRAG hands the model lists entities, relations and chunks but
    not where each came from, so provenance is looked up in the stored graph. A node or
    edge whose source is `custom_kg` was seeded from entities.yaml by seed_graph.py, not
    extracted by the LLM."""
    import networkx as nx
    g = nx.read_graphml(ROOT / "rag_storage" / "graph_chunk_entity_relation.graphml")
    chunks = json.loads((ROOT / "rag_storage" / "kv_store_text_chunks.json").read_text())
    chunk_src = [(c["content"][:200], c.get("file_path", "?")) for c in chunks.values()]
    return g, chunk_src


def parse_context(ctx: str):
    """Split the context block the model saw into entities, relations and text chunks.
    The block is cut at max_chars, so its last JSON line can be incomplete: skip it."""
    out, section = {"entities": [], "relations": [], "chunks": []}, None
    for line in ctx.splitlines():
        if line.startswith("Knowledge Graph Data (Entity)"):
            section = "entities"
        elif line.startswith("Knowledge Graph Data (Relationship)"):
            section = "relations"
        elif line.startswith("Document Chunks"):
            section = "chunks"
        elif section and line.startswith("{"):
            try:
                out[section].append(json.loads(line))
            except json.JSONDecodeError:
                out.setdefault("cut", True)
    return out


def source_of(attrs) -> str:
    src = (attrs or {}).get("file_path", "?").split("<SEP>")[0]
    return "seeded from entities.yaml" if src == "custom_kg" else src


def mentioned(name: str, text: str) -> bool:
    """Whether an entity name appears in the explanation (case-insensitive)."""
    norm = lambda s: s.lower().replace("_", " ")
    return len(name) >= 3 and norm(name) in norm(text)


def provenance_dot(parts, narrative: str, g) -> str:
    """DOT for the retrieved subgraph. Navy = named in the explanation; pale = retrieved
    but not used. Hover a node or edge for its description and source document."""
    q = lambda s: '"' + s.replace("\\", "\\\\").replace('"', "'") + '"'
    nodes = {e["entity"]: e.get("description", "") for e in parts["entities"]}
    for r in parts["relations"]:
        nodes.setdefault(r["entity1"], ""); nodes.setdefault(r["entity2"], "")
    lines = ['digraph G { rankdir=LR; bgcolor="transparent"; '
             'node [shape=box, style="rounded,filled", fontname="Arial", fontsize=10]; '
             'edge [fontname="Arial", fontsize=8, color="#8496B0", fontcolor="#5F6B7A"];']
    for name, desc in nodes.items():
        used = mentioned(name, narrative)
        tip = f"{desc.split('<SEP>')[0][:300]}\n[source: {source_of(g.nodes.get(name))}]"
        style = 'fillcolor="#1E3765", fontcolor="white"' if used else 'fillcolor="#E8EDF4", fontcolor="#1E3765", color="#B8C4D9"'
        lines.append(f"{q(name)} [{style}, tooltip={q(tip)}];")
    for r in parts["relations"]:
        a, b = r["entity1"], r["entity2"]
        attrs = g.edges[a, b] if g.has_edge(a, b) else {}
        kw = attrs.get("keywords", "").split(",")[0][:24]
        tip = f"{r.get('description', '')[:300]}\n[source: {source_of(attrs)}]"
        lines.append(f"{q(a)} -> {q(b)} [label={q(kw)}, tooltip={q(tip)}];")
    return "\n".join(lines + ["}"])


def chunk_source(content: str, chunk_src) -> str:
    head = content[:200]
    return next((src for start, src in chunk_src if start[:120] == head[:120]), "?")


def show_provenance(ctx: str, narrative: str) -> None:
    """Where one persona's explanation came from: device lookup, graph, passages."""
    g, chunk_src = load_graph_index()
    parts = parse_context(ctx)
    if not (parts["entities"] or parts["relations"] or parts["chunks"]):
        st.warning("Retrieval returned nothing for this role, so this explanation was written "
                   "from the device lookup and the alert alone.")
    st.markdown("**1 · Device lookup** (table join, no model)")
    st.info(ctx.split("\n", 1)[0])
    n_used = sum(mentioned(e["entity"], narrative) for e in parts["entities"])
    st.markdown(f"**2 · Knowledge-graph entries retrieved** — {len(parts['entities'])} entities, "
                f"{len(parts['relations'])} relations; **{n_used} named in the explanation** (navy). "
                "Hover a box or an arrow for its description and source document.")
    st.graphviz_chart(provenance_dot(parts, narrative, g), use_container_width=True)
    used = [e for e in parts["entities"] if mentioned(e["entity"], narrative)]
    if used:
        st.dataframe([{"entity in the explanation": e["entity"],
                       "source document": source_of(g.nodes.get(e["entity"])),
                       "description": e.get("description", "").split("<SEP>")[0][:160]} for e in used],
                     hide_index=True, use_container_width=True)
    st.markdown(f"**3 · Passages retrieved** — {len(parts['chunks'])} text chunks")
    for c in parts["chunks"]:
        text = c.get("content", "")
        with st.expander(f"{chunk_source(text, chunk_src)} · {text.splitlines()[0].lstrip('# ')[:70]}"):
            st.markdown(text[:1500] + (" …" if len(text) > 1500 else ""))
    if parts.get("cut"):
        st.caption("The context is capped at 9,000 characters, so the last entry was cut off "
                   "before reaching the model and is not shown.")


# ---------------------------------------------------------------- graphics
NAVY, MID, PALE, RED, ORANGE = "#1E3765", "#8496B0", "#D9DEE7", "#B64342", "#E07B39"

PIPELINE = ["IDS alert", "SHAP attribution", "Device lookup", "Retrieval per role", "Explanation per role"]


def pipeline_strip(done: int, active: int | None = None) -> str:
    """HTML strip of the five pipeline steps: done (navy), running (outlined), to do (pale)."""
    cells = []
    for i, name in enumerate(PIPELINE):
        if i < done:
            style, mark = f"background:{NAVY};color:white;", "✓ "
        elif i == active:
            style, mark = f"background:white;color:{NAVY};border:2px solid {NAVY};", "… "
        else:
            style, mark = f"background:#EEF1F6;color:{MID};", ""
        cells.append(f'<div style="flex:1;padding:8px 6px;border-radius:6px;text-align:center;'
                     f'font-size:0.85rem;{style}">{mark}{i + 1} · {name}</div>')
    arrow = f'<div style="align-self:center;color:{MID}">➜</div>'
    return f'<div style="display:flex;gap:6px;margin:4px 0 14px 0">{arrow.join(cells)}</div>'


def shap_chart(ev):
    """Horizontal bars of the top SHAP contributions toward 'attack'."""
    import altair as alt
    import pandas as pd
    df = pd.DataFrame([{"feature": f.name, "SHAP": f.shap, "value": f"value = {f.value:g}"} for f in ev.top_features])
    base = alt.Chart(df).encode(
        y=alt.Y("feature:N", sort="-x", title=None, axis=alt.Axis(labelOverlap=False, labelLimit=220)),
        x=alt.X("SHAP:Q", title="SHAP toward 'attack'", scale=alt.Scale(domain=[0, df.SHAP.max() * 1.35]),
              axis=alt.Axis(tickCount=3, format=".2f", labelOverlap=True)))
    bars = base.mark_bar(color=MID).encode(tooltip=["feature", "SHAP", "value"])
    labels = base.mark_text(align="left", dx=4, color=NAVY, fontSize=11).encode(text=alt.Text("SHAP:Q", format="+.3f"))
    return (bars + labels).properties(height=170).configure(background="white")


# Approximate positions for the standard IEEE 14-bus one-line diagram.
BUS_XY = {1: (0, 3), 2: (1.2, 1), 3: (3.4, 0), 4: (3.4, 2), 5: (1.6, 3), 6: (1.6, 5), 7: (4.6, 3.2),
          8: (5.6, 3.2), 9: (4.6, 4.4), 10: (3.6, 5.2), 11: (2.6, 5.6), 12: (0.6, 6.4), 13: (1.8, 6.8), 14: (3.8, 6.6)}


@st.cache_data(show_spinner=False)
def grid_branches():
    """Lines and transformers from the generated topology file: [(name, from, to, breaker)]."""
    out = []
    for line in (ROOT / "knowledge_base" / "topology" / "ieee14_grid.md").read_text().splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 6 and re.fullmatch(r"[LT]\d+", cells[0]):
            out.append((cells[0], int(cells[1]), int(cells[2]), cells[5]))
    return out


def grid_map(ev, rec):
    """IEEE 14-bus map: the affected device's bus and breakers, plus the simulated outcome."""
    import altair as alt
    import pandas as pd
    dev = next((d for d in devices().values() if d.get("ip") == ev.dst_ip), None)
    ctrl = set(dev.get("controls_breakers", [])) if dev else set()
    cons = rec["gold_facts"]["physical_consequence"] if rec else ""
    over = {(m[0], int(m[1])): float(m[2]) for m in re.findall(r"(line|trafo) (\d+) @ ([\d.]+)%", cons)}
    lowv = {int(b) for b in re.findall(r"bus (\d+) @", cons)}
    opened = set(rec.get("opened_breakers", [])) if rec else set()
    rows = []
    for name, a, b, brk in grid_branches():
        kind = ("line" if name[0] == "L" else "trafo", int(name[1:]))
        state = ("opened in the simulation" if brk in opened
                 else f"overloaded {over[kind]:.0f}%" if kind in over
                 else "controlled by the device" if brk in ctrl else "normal")
        (x, y), (x2, y2) = BUS_XY[a], BUS_XY[b]
        rows.append({"x": x, "y": y, "x2": x2, "y2": y2, "state": state, "breaker": brk,
                     "branch": f"{name}: bus {a} to bus {b}", "kind": "trafo" if name[0] == "T" else "line",
                     "mx": (x + x2) / 2, "my": (y + y2) / 2,
                     "label": "open" if brk in opened else f"{over[kind]:.0f}%" if kind in over else ""})
    br = pd.DataFrame(rows)
    states = sorted(set(br.state))
    color = alt.Color("state:N", legend=None, scale=alt.Scale(
        domain=states, range=[PALE if t == "normal" else NAVY if t.startswith("controlled")
                             else ORANGE if t.startswith("opened") else RED for t in states]))
    lines = alt.Chart(br).mark_rule(strokeWidth=3).encode(
        x=alt.X("x:Q", axis=None, scale=alt.Scale(domain=[-0.5, 6.2])),
        y=alt.Y("y:Q", axis=None, scale=alt.Scale(domain=[7.3, -0.6])),
        x2="x2:Q", y2="y2:Q", color=color,
        strokeDash=alt.condition("datum.kind == 'trafo'", alt.value([5, 3]), alt.value([1, 0])),
        tooltip=["branch", "breaker", "state"])
    pct = alt.Chart(br[br.label != ""]).mark_text(fontSize=11, fontWeight="bold", dy=-8).encode(
        x="mx:Q", y="my:Q", text="label:N",
        color=alt.Color("label:N", legend=None, scale=alt.Scale(
            domain=sorted(set(br.label) - {""}), range=[ORANGE if l == "open" else RED for l in sorted(set(br.label) - {""})])))
    buses = pd.DataFrame([{"bus": k, "x": x, "y": y,
                           "role": "device bus" if dev and dev.get("bus") == k else
                                   "under-voltage" if k in lowv else "bus"} for k, (x, y) in BUS_XY.items()])
    roles = sorted(set(buses.role))
    bcolor = alt.Color("role:N", legend=None, scale=alt.Scale(
        domain=roles, range=[NAVY if t == "device bus" else "#F2C94C" if t == "under-voltage" else "white" for t in roles]))
    dots = alt.Chart(buses).mark_circle(size=520, stroke=NAVY, strokeWidth=1.5, opacity=1).encode(
        x="x:Q", y="y:Q", color=bcolor, tooltip=["bus", "role"])
    nums = alt.Chart(buses).mark_text(fontSize=11, fontWeight="bold").encode(
        x="x:Q", y="y:Q", text="bus:N",
        color=alt.condition("datum.role == 'device bus'", alt.value("white"), alt.value(NAVY)))
    chart = alt.layer(lines, pct, dots, nums).resolve_scale(color="independent")   # lines and buses use separate colour scales
    return chart.properties(height=330).configure(background="white").configure_view(strokeWidth=0), dev, cons


def run_tag(backend: str, model_id: str) -> str:
    """Folder of the scored experiment run for a dashboard model."""
    return (f"ollama-{model_id.replace(':', '-')}" if backend == "ollama"
            else f"openai-{model_id.replace('/', '-')}")


@st.cache_data(show_spinner=False)
def stored_scores(tag: str):
    p = ROOT / "experiments" / "results" / tag / "cpas_scores.json"
    return json.loads(p.read_text())["rows"] if p.exists() else None


def score_charts(rows, scenario_id: str):
    """CPAS by role and tier, and the four dimensions at tier C, for one scenario."""
    import altair as alt
    import pandas as pd
    rs = [r for r in rows if r["scenario"] == scenario_id]
    df = pd.DataFrame([{"role": PERSONA_LABEL[r["persona"]], "tier": f"Tier {r['tier']}", "CPAS": r["cpas"],
                        "hallucination": "yes" if r["H"] else "no"} for r in rs])
    order = [PERSONA_LABEL[p] for p in PERSONAS]
    tiers = alt.Chart(df).mark_bar().encode(
        x=alt.X("role:N", sort=order, title=None, axis=alt.Axis(labelAngle=0)),
        xOffset=alt.XOffset("tier:N"),
        y=alt.Y("CPAS:Q", scale=alt.Scale(domain=[-1, 5]), title="CPAS"),
        color=alt.Color("tier:N", scale=alt.Scale(range=[PALE, MID, NAVY]), legend=alt.Legend(title=None, orient="top")),
        tooltip=["role", "tier", "CPAS", "hallucination"]).properties(height=230)
    dims = {"D": "D", "C": "C", "A": "A", "R": "R"}
    dd = pd.DataFrame([{"role": PERSONA_LABEL[r["persona"]], "dimension": dims[d], "score": r[d]}
                       for r in rs if r["tier"] == "C" for d in dims])
    heat = alt.Chart(dd).mark_rect().encode(
        x=alt.X("dimension:N", sort=list(dims.values()), title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("role:N", title=None, sort=[PERSONA_LABEL[p] for p in PERSONAS]),
        color=alt.Color("score:Q", scale=alt.Scale(domain=[1, 5], range=["#F2F4F8", NAVY]), legend=None),
        tooltip=["role", "dimension", "score"])
    txt = alt.Chart(dd).mark_text(fontSize=13, fontWeight="bold").encode(
        x=alt.X("dimension:N", sort=list(dims.values())), y=alt.Y("role:N", sort=[PERSONA_LABEL[p] for p in PERSONAS]),
        text="score:Q", color=alt.condition("datum.score >= 3.5", alt.value("white"), alt.value(NAVY)))
    return tiers.configure(background="white"), (heat + txt).properties(height=150).configure(background="white"), rs


@st.cache_data(show_spinner="loading scenarios…")
def load_scenarios():
    return [json.loads(p.read_text()) for p in sorted(SCEN.glob("scenario_*.json"))]


@st.cache_resource(show_spinner="loading capture (320k flows)…")
def load_test_split():
    from caie.ids.dataset import load_raw, split
    df = load_raw()
    X_tr, X_te, y_tr, y_te, m_tr, m_te = split(df)
    return X_te, m_te, df.loc[X_te.index, "Label"]


@st.cache_data(show_spinner=False)
def devices():
    import yaml
    d = yaml.safe_load((ROOT / "knowledge_base" / "entities.yaml").read_text())
    return {x["id"]: x for x in d["devices"]}


def event_from_flow(row, model, feats, dst_id: str, k: int = 5) -> AnomalyEvent:
    """Run the REAL pipeline on a flow record: RandomForest -> SHAP -> AnomalyEvent.

    `dst_id` is the authored target device. It has to be chosen rather than read from the
    flow because of the data reality this project is built around (decision log D24): no
    attack flow in the SANDI-2024 capture targets a real RTU — attack traffic lives on the
    121.x testbed subnet, only benign traffic reaches 10.0.0.x. So a genuine attack flow
    yields working tiers A and B and a DEAD tier C, since the device join correctly
    reports no grid asset at 121.x. Pairing real flow statistics with an authored target
    is exactly what `scripts/make_fact_sheets.py` does to build the scenarios.
    """
    d = devices()[dst_id]
    proba = float(model.predict_proba(row[feats].to_frame().T.astype(float))[0, 1])
    return AnomalyEvent(
        flow_id=str(row.name), src_ip="121.142.26.78", dst_ip=d["ip"], dst_port=2404,
        prediction="attack" if proba >= 0.5 else "normal", confidence=proba,
        top_features=top_attributions(model, feats, row, k))


def tier_a(ev: AnomalyEvent) -> str:
    return (f"INTRUSION ALERT\nprediction: {ev.prediction}\n"
            f"confidence: {ev.confidence:.2f}\ndestination: {ev.dst_ip}:{ev.dst_port}")


def parse_alert(text: str, scenarios) -> list[dict]:
    """Resolve a pasted tier-A alert to the flows it could be. Returns ALL equally-good
    matches, not the first.

    A tier-A alert carries destination, prediction and confidence — and that is often not
    enough to identify the incident: several scenarios hit the same RTU at confidence 1.00.
    Silently picking one would hide the very thing this demo exists to show, namely how
    little an unenriched alert actually tells you.
    """
    ip = re.search(r"destination:\s*([\d.]+)(?::(\d+))?", text)
    conf = re.search(r"confidence:\s*([\d.]+)", text)
    if not ip:
        return []
    cands = [s for s in scenarios if s["anomaly_event"]["dst_ip"] == ip.group(1)]
    if cands and conf:
        target = float(conf.group(1))
        best = min(abs(s["anomaly_event"]["confidence"] - target) for s in cands)
        cands = [s for s in cands
                 if abs(s["anomaly_event"]["confidence"] - target) == best]
    return cands


# ---------------------------------------------------------------- sidebar
st.sidebar.title("⚡ CAIE")
st.sidebar.caption("Context-Aware Intrusion Explanation")
# Opens on the model the presentation's worked example and demo video use.
DEFAULT_MODEL = "qwen3.8-27b  (open, 2026)"
label = st.sidebar.selectbox("Contextualizer LLM", list(MODELS),
                             index=list(MODELS).index(DEFAULT_MODEL))
backend, model_id = MODELS[label]
if backend == "ollama":
    st.sidebar.info("Runs on this machine: no internet needed, nothing is sent out. "
                    "Slower (~30 s/persona).")
else:
    st.sidebar.caption("via OpenRouter · ~5 s/persona · ~$0.02 per run")
show_ctx = st.sidebar.checkbox("show retrieved context", value=False)
show_gold = st.sidebar.checkbox("show gold facts (answer key)", value=False)

scenarios = load_scenarios()

# ---------------------------------------------------------------- input
st.title("From alert to explanation")
st.caption("The same incident at three levels of grounding. Tiers A and B are computed "
           "from the model; tier C adds retrieved context and role conditioning.")
strip = st.empty()                              # pipeline progress, filled once there is an alert

tab_pick, tab_flow, tab_search, tab_paste = st.tabs(
    ["Pick a scenario", "Paste a flow record", "Search the capture", "Resolve an alert"])
rec, ev = None, None

with tab_pick:
    labels = [f"{s['scenario_id']}  ·  {s['gold_facts']['attack_class']}  ·  "
              f"{s['kind']}  ·  {s.get('consequence_class','n/a')}" for s in scenarios]
    rec = scenarios[st.selectbox("incident", range(len(scenarios)),
                                 format_func=lambda i: labels[i], label_visibility="collapsed")]
    ev = AnomalyEvent.from_dict(rec["anomaly_event"])

with tab_flow:
    st.caption("Paste a flow record — 78 comma-separated values, or a CSV row from the "
               "capture. The IDS and SHAP run on it for real; nothing is looked up.")
    model, feats = load_model()
    raw = st.text_area("flow", height=110, label_visibility="collapsed",
                       placeholder=", ".join(feats[:6]) + ", …  (78 values)")
    tgt = st.selectbox("target device (authored overlay — see note below)",
                       [d for d in devices() if devices()[d].get("bus")], key="flow_tgt")
    if raw.strip():
        vals = [v.strip() for v in re.split(r"[,\s]+", raw.strip()) if v.strip()]
        if len(vals) != len(feats):
            st.error(f"Expected {len(feats)} values, got {len(vals)}. "
                     f"Order must match `models/feature_list.json`.")
        else:
            try:
                import pandas as pd
                row = pd.Series([float(v) for v in vals], index=feats, name="pasted")
                ev = event_from_flow(row, model, feats, tgt); rec = None
                st.success(f"IDS + SHAP computed on your input → target {tgt}", icon="✅")
            except ValueError as e:
                st.error(f"Could not parse as numbers: {e}")

with tab_search:
    st.caption("Pick a real captured flow. Tiers A and B are computed on it live.")
    X_te, m_te, labels_te = load_test_split()
    c1, c2, c3 = st.columns([2, 1, 1])
    lab = c1.selectbox("attack class", sorted(labels_te.unique()), key="s_lab")
    tgt2 = c2.selectbox("target device", [d for d in devices() if devices()[d].get("bus")], key="s_tgt")
    pool = X_te.index[(labels_te == lab).values]
    n = c3.number_input(f"row (of {len(pool):,})", 0, max(len(pool) - 1, 0), 0, key="s_n")
    if st.button("Analyse this flow", key="s_go"):
        model, feats = load_model()
        idx = pool[int(n)]
        st.session_state["searched"] = (idx, tgt2)
    if "searched" in st.session_state:
        idx, t = st.session_state["searched"]
        model, feats = load_model()
        ev = event_from_flow(X_te.loc[idx], model, feats, t); rec = None
        st.success(f"flow `{m_te.loc[idx,'Flow ID']}` · true label **{labels_te.loc[idx]}** "
                   f"· real dst `{m_te.loc[idx,'Dst IP']}` → analysed against **{t}**", icon="✅")
        st.caption("The real destination is the testbed attack subnet; no capture flow targets "
                   "an RTU (D24), so the physical target is the authored overlay.")

with tab_paste:
    st.caption("Resolve a tier-A alert back to a known incident. Its real value is showing "
               "how little an alert identifies.")
    txt = st.text_area("alert", height=110, label_visibility="collapsed",
                       placeholder="INTRUSION ALERT\nprediction: attack\nconfidence: 1.00\n"
                                   "destination: 10.0.0.1:2404")
    if txt.strip():
        hits = parse_alert(txt, scenarios)
        if not hits:
            st.error("No known flow matches that destination.")
        else:
            if len(hits) > 1:
                st.warning(f"**This alert matches {len(hits)} different incidents.** Destination "
                           f"and confidence do not identify which one — that is how little a "
                           f"tier-A alert carries.", icon="⚠️")
                rec = hits[st.radio("which incident?", range(len(hits)), horizontal=True,
                                    format_func=lambda i: f"{hits[i]['scenario_id']} · "
                                                          f"{hits[i]['gold_facts']['attack_class']}")]
            else:
                rec = hits[0]
                st.info(f"Resolved to **{rec['scenario_id']}**.", icon="✅")
            ev = AnomalyEvent.from_dict(rec["anomaly_event"])
            st.caption("A tier-A alert carries no flow features, so SHAP is recovered from the "
                       "underlying record — it cannot be computed from the pasted text.")

if ev is None:
    st.stop()

go = st.button("Explain this incident", type="primary", use_container_width=True)

# ---------------------------------------------------------------- tiers A & B
c1, c2 = st.columns(2)
with c1:
    st.subheader("Tier A · IDS alone")
    st.caption("What a control room gets today")
    st.code(tier_a(ev), language=None)
with c2:
    st.subheader("Tier B · + SHAP")
    st.caption("XAI, but nothing physical to attach it to")
    st.code(evidence_block(ev), language=None)
    st.altair_chart(shap_chart(ev), use_container_width=True, theme=None)
    st.caption("The same five features as a chart: which numbers pushed the model toward 'attack'.")

strip.markdown(pipeline_strip(done=3), unsafe_allow_html=True)

# ---------------------------------------------------------------- the grid
st.subheader("Where this happens on the grid")
gmap, dev, cons = grid_map(ev, rec)
g1, g2 = st.columns([3, 2])
with g1:
    st.altair_chart(gmap, use_container_width=True, theme=None)
with g2:
    if dev:
        st.markdown(f"**{dev['id']}** ({ev.dst_ip}) sits at **bus {dev['bus']}** (navy) and controls "
                    f"{', '.join(dev.get('controls_breakers', []))} (navy lines).")
    else:
        st.markdown(f"{ev.dst_ip} is not a grid device, so nothing is highlighted.")
    if rec is None:
        st.caption("Live flow: the physical consequence is simulated only for the scenario set.")
    else:
        opened = ", ".join(rec.get("opened_breakers", [])) or "none"
        st.markdown(f"**Simulated outage:** {opened} opened (orange, marked \"open\").")
        if "overloads" in cons:
            st.markdown("**Consequence:** red lines are overloaded (percent of rating)"
                        + ("; yellow buses are under-voltage." if "voltage" in cons else "."))
        else:
            st.markdown(f"**Consequence:** {cons.split('(')[0].strip()}.")
    st.caption("IEEE 14-bus test system; dashed lines are transformers. The consequence comes from "
               "the power-flow simulation and is the judge's answer key. It is not given to the "
               "contextualizer, which is why the cascading-impact score is capped.")

if show_gold and rec is not None:
    with st.expander("gold facts (the judge's answer key)"):
        st.json(rec["gold_facts"])
elif show_gold:
    st.caption("No gold facts — this flow was analysed live, not drawn from the scenario set.")

# ---------------------------------------------------------------- tier C
st.subheader("Tier C · + retrieved context, per role")
st.caption(f"contextualizer LLM: `{model_id}`")

if go:
    import os
    os.environ["CAIE_SYNTH_BACKEND"], os.environ["CAIE_SYNTH_MODEL"] = backend, model_id
    for m in [k for k in sys.modules if k.startswith("caie.contextualizer.synthesize")]:
        del sys.modules[m]                      # re-read the env vars on switch
    from caie.contextualizer.retrieve import retrieve_context
    from caie.contextualizer.synthesize import synthesize_one

    rag = load_rag()
    cols = st.columns(3)
    results = {}                                # persona -> (context, explanation)
    t0 = time.time()
    for col, persona in zip(cols, PERSONAS):
        with col:
            st.markdown(f"**{PERSONA_LABEL[persona]}**")
            with st.spinner("retrieving + writing…"):
                strip.markdown(pipeline_strip(done=3, active=3), unsafe_allow_html=True)
                ctx = event_loop().run_until_complete(retrieve_context(rag, ev, persona))
                strip.markdown(pipeline_strip(done=4, active=4), unsafe_allow_html=True)
                try:
                    out = synthesize_one(ctx, persona)
                except Exception as e:
                    st.error(f"{type(e).__name__}: {e}"); continue
            st.markdown(out)
            results[persona] = (ctx, out)
            if show_ctx:
                with st.expander(f"context given to the model ({len(ctx):,} chars)"):
                    st.text(ctx)
    st.success(f"three role-specific explanations in {time.time()-t0:.1f}s")
    strip.markdown(pipeline_strip(done=5), unsafe_allow_html=True)

    # ------------------------------------------------------------ provenance
    st.subheader("Where each explanation came from")
    st.caption("Each role ran its own retrieval. Full width, one tab per role, so the graph is readable.")
    tabs = st.tabs([PERSONA_LABEL[p] for p in results])
    for tab, (persona, (ctx, out)) in zip(tabs, results.items()):
        with tab:
            show_provenance(ctx, out)
else:
    st.info("Press **Explain this incident** to run retrieval and write the explanations live.")

# ---------------------------------------------------------------- stored judge scores
if rec is not None:
    st.subheader("How the judge scored this scenario in the experiment")
    rows = stored_scores(run_tag(backend, model_id))
    if rows is None:
        st.caption(f"No scored run for `{model_id}`.")
    else:
        tiers_c, dims_c, rs = score_charts(rows, rec["scenario_id"])
        s1, s2 = st.columns([3, 2])
        with s1:
            st.altair_chart(tiers_c, use_container_width=True, theme=None)
        with s2:
            st.markdown("**Tier C, by dimension** (1 to 5)")
            st.caption("D domain grounding · C cascading impact · A actionability · R role resonance")
            st.altair_chart(dims_c, use_container_width=True, theme=None)
            hal = [PERSONA_LABEL[r["persona"]] for r in rs if r["tier"] == "C" and r["H"]]
            st.markdown("**Hallucination at tier C:** " + (", ".join(hal) if hal else "none"))
        st.caption(f"Stored scores from the scored run of `{model_id}` (claude-opus-5 judge, median of "
                   "3 passes). A live run above can word things differently, so its score could differ.")
