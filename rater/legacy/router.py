"""Policy facts -> kaunsi sheets use karni hain. Pure code, koi LLM nahi."""
import os
import yaml

DEFAULT_ROUTING = os.path.join(os.path.dirname(os.path.abspath(__file__)), "routing.yaml")

def route(facts, routing_path=None):
    cfg = yaml.safe_load(open(routing_path or DEFAULT_ROUTING))["sheets"]
    vc, pt = facts.get("vehicle_class"), facts.get("policy_type")
    if not vc or not pt:
        return {"status": "ambiguous", "reason": "vehicle_class ya policy_type missing"}
    grids = [s for s in cfg if s["role"] == "rate_grid"
             and s["vehicle_class"] == vc and s["policy_type"] in (pt, "any")]
    if not grids:
        return {"status": "unsupported",
                "reason": f"{vc} + {pt} ke liye is workbook mein koi rate sheet nahi hai"}
    if len(grids) > 1:
        return {"status": "ambiguous", "reason": "ek se zyada sheets match hui",
                "candidates": [g["sheet"] for g in grids]}
    g = grids[0]
    return {"status": "routed", "rate_sheet": g["sheet"], "rto_map_sheet": g["rto_map_sheet"],
            "rto_map_column": g["rto_map_column"], "needs_review": g["needs_review"]}

if __name__ == "__main__":
    cases = {
      "Go Digit SATP car":      {"vehicle_class": "private_car", "policy_type": "standalone_tp"},
      "Comprehensive car":      {"vehicle_class": "private_car", "policy_type": "comprehensive"},
      "Bike SATP":              {"vehicle_class": "two_wheeler", "policy_type": "standalone_tp"},
      "Policy type missing":    {"vehicle_class": "private_car"},
    }
    for k, v in cases.items():
        print(f"{k:22} -> {route(v)}")
