"""caie — Context-aware Cyber-physical Intrusion Response.

Three-layer pipeline:
  ids            Layer 1  flow-based intrusion detection
  xai            Layer 2  SHAP attribution -> anomaly-event JSON
  contextualizer Layer 3  LightRAG + multi-persona synthesizer
  evaluation              CPAS metric + LLM-as-judge harness
  schemas                 shared data contracts (the JSON boundary)
"""
__version__ = "0.0.1"

# Display names for the persona keys, used by every figure, table and the demo app.
# The KEYS are frozen: they are in every result file and filename. "regulator" is shown as
# "Compliance officer" because that is what configs/personas/regulator.md defines — the
# person inside the utility who decides whether to report, not the outside regulator.
PERSONA_LABEL = {
    "operator": "Operator",
    "data_scientist": "Data scientist",
    "regulator": "Compliance officer",
}
