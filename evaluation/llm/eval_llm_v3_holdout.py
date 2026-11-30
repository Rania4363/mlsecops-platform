#!/usr/bin/env python3
import csv, json, re, subprocess, sys, time

NS = "ml-training"
SCENARIOS = [
    ("h_derive_04", "0.4", "1.0"),
    ("h_derive_07", "0.7", "1.0"),
    ("h_derive_09", "0.9", "1.0"),
    ("h_concept_02", "0.0", "0.2"),
    ("h_concept_05", "0.0", "0.5"),
    ("h_concept_08", "0.0", "0.8"),
    ("h_mix_04_05", "0.4", "0.5"),
    ("h_mix_07_08", "0.7", "0.8"),
]
REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 3


def sh(*a, inp=None):
    return subprocess.run(a, input=inp, capture_output=True, text=True).stdout.strip()


def run_wf(template, params):
    plist = "".join(f'      - name: {k}\n        value: "{v}"\n' for k, v in params.items())
    manifest = (
        "apiVersion: argoproj.io/v1alpha1\nkind: Workflow\nmetadata:\n"
        f"  generateName: eval-\n  namespace: {NS}\nspec:\n"
        f"  workflowTemplateRef:\n    name: {template}\n"
        f"  arguments:\n    parameters:\n{plist}"
    )
    name = sh("kubectl", "create", "-o", "name", "-f", "-", inp=manifest).split("/")[-1]
    phase = ""
    for _ in range(360):
        phase = sh("kubectl", "get", "wf", name, "-n", NS, "-o", "jsonpath={.status.phase}")
        if phase in ("Succeeded", "Failed", "Error"):
            break
        time.sleep(5)
    logs = sh("kubectl", "logs", "-n", NS, "-l", f"workflows.argoproj.io/workflow={name}", "-c", "main", "--tail=-1")
    return phase, logs


out = open("eval_llm_v3_holdout.csv", "w", newline="")
w = csv.writer(out)
w.writerow(["scenario", "rep", "mode", "roc_auc_drop", "regles", "llm_action",
            "accord", "latence_s", "llm_ok", "recopie_ok", "explication"])
for sc, drift, concept in SCENARIOS:
    for rep in range(1, REPS + 1):
        _, dlog = run_wf("churn-drift-check", {"drift": drift, "concept": concept})
        m = re.search(r'"roc_auc_drop":\s*(-?[0-9.eE-]+)', dlog)
        drop = m.group(1) if m else ""
        for mode in ("decide",):
            _, alog = run_wf("churn-agent-observe", {"llm-mode": mode})
            r = re.search(r"DECISION:\s*(\S+)", alog)
            l = re.search(r"^LLM:\s*(\{.*\})\s*$", alog, re.M)
            j = json.loads(l.group(1)) if l else {}
            adv = j.get("advice", {})
            row = [sc, rep, mode, drop, r.group(1) if r else "", adv.get("action", ""),
                   j.get("agrees", ""), j.get("latency_s", ""), j.get("ok", ""), j.get("recopie_ok", ""),
                   adv.get("explication", j.get("error", ""))]
            w.writerow(row)
            out.flush()
            print(sc, rep, mode, "règles=" + row[4], "llm=" + str(row[5]),
                  "latence=" + str(row[7]), flush=True)
print("TERMINÉ", flush=True)
