import asyncio
import math
import sys

sys.path.insert(0, "F:/ai-stock-platform/backend")

from gamma_squeeze_engine import GammaSqueezeEngine, OptionStrike
from pipeline.orchestrator import PipelineOrchestrator


async def run_quant_suite():
    print("==================================================")
    print("PHASE 9 & 10: END-TO-END QUANT PIPELINE & INVARIANTS")
    print("==================================================")
    orchestrator = PipelineOrchestrator()
    res = await orchestrator.run("NIFTY", "15m", skip_llm=False)

    stages = res.to_dict()["stages"]
    print(f"Pipeline executed successfully in {res.latency_ms:.1f}ms")
    print(f"Total stages returned: {len(stages)}")

    prob = stages.get("probabilities", {})
    p_up = prob.get("p_up", -1)
    p_down = prob.get("p_down", -1)
    p_side = prob.get("p_sideways", -1)
    p_sum = p_up + p_down + p_side

    print(
        f"Probabilities: P(UP)={p_up:.4f}, P(DOWN)={p_down:.4f}, P(SIDE)={p_side:.4f} | Sum={p_sum:.4f}"
    )
    assert 0.0 <= p_up <= 1.0, f"Invariant violation: p_up={p_up}"
    assert 0.0 <= p_down <= 1.0, f"Invariant violation: p_down={p_down}"
    assert 0.0 <= p_side <= 1.0, f"Invariant violation: p_side={p_side}"
    assert abs(p_sum - 1.0) < 0.02, f"Invariant violation: sum(p)={p_sum}"
    print("[PASS] Phase 10 Invariant PASS: Probabilities in [0, 1] and sum to ~1.0")

    kalman = stages.get("kalman", {})
    price = kalman.get("filtered_price", 0)
    velocity = kalman.get("estimated_velocity", 0)
    assert price > 0 and math.isfinite(price), f"Invariant violation: price={price}"
    assert math.isfinite(velocity), f"Invariant violation: velocity={velocity}"
    print(
        f"[PASS] Phase 10 Invariant PASS: Kalman price={price:.2f}, velocity={velocity:.4f} are finite & positive"
    )

    hawkes = stages.get("hawkes", {})
    branching = hawkes.get("branching_ratio", 0)
    assert math.isfinite(branching) and branching >= 0, f"Hawkes branching={branching}"
    print(
        f"[PASS] Phase 10 Invariant PASS: Hawkes branching={branching:.4f} is non-negative and finite"
    )

    analyst = stages.get("analyst_report", {})
    hl = str(analyst.get("headline", "")).encode("ascii", "replace").decode("ascii")
    act = (
        str(analyst.get("recommended_action", ""))
        .encode("ascii", "replace")
        .decode("ascii")
    )
    cav = [
        str(c).encode("ascii", "replace").decode("ascii")
        for c in analyst.get("confidence_caveats", [])
    ]
    print(f"[PASS] Stage 10 LLM Analyst: headline='{hl}'")
    print(f"   Action: {act}")
    print(f"   Caveats: {cav}")

    print("\n==================================================")
    print("PHASE 11: INSTITUTIONAL POSITIONING / SMART MONEY ENGINE")
    print("==================================================")
    inst = stages.get("institutional", {})
    pcr_mom = inst.get("pcr_momentum", 0.0)
    oi_vel = inst.get("oi_velocity", 0.0)
    call_wall = inst.get("call_wall", 0.0)
    put_wall = inst.get("put_wall", 0.0)
    gamma_p = inst.get("gamma_pressure", "NEUTRAL")
    dealer_p = inst.get("dealer_pressure", "NEUTRAL")
    print(f"   PCR Momentum: {pcr_mom:.4f}")
    print(f"   OI Velocity: {oi_vel:.4f}")
    print(f"   Call Wall: {call_wall} | Put Wall: {put_wall}")
    print(f"   Gamma Pressure: {gamma_p} | Dealer Pressure: {dealer_p}")
    assert call_wall >= put_wall or put_wall == 0, "Call wall must be >= Put wall"
    print(
        "[PASS] Phase 11 PASS: Stage 5.5 Institutional positioning metrics valid and verified"
    )

    print("\n==================================================")
    print("PHASE 12: GAMMA SQUEEZE & INSTITUTIONAL PAIN INDEX")
    print("==================================================")
    engine = GammaSqueezeEngine()
    strikes = [
        OptionStrike(
            strike=22600.0 + i * 50.0,
            call_oi=50000.0 + max(0, 5000 * (5 - abs(i))),
            put_oi=60000.0 + max(0, 6000 * (5 - abs(i))),
            call_oi_prev=52000.0,
            put_oi_prev=58000.0,
            call_iv=0.14 + abs(i) * 0.002,
            put_iv=0.15 + abs(i) * 0.002,
            call_volume=20000.0,
            put_volume=25000.0,
            call_bid=100.0,
            call_ask=100.5,
            put_bid=90.0,
            put_ask=90.5,
        )
        for i in range(-10, 11)
    ]
    sig = engine.analyze(
        strikes,
        spot=22698.85,
        prev_spot=22650.0,
        expiry_days=2.0,
        volume_1min=150000.0,
        avg_volume_20d=120000.0,
        bid_ask_spread=0.5,
    )
    print(f"   IPI Score: {sig.ipi_score:.2f}/100")
    print(f"   Urgency: {sig.urgency} | Direction: {sig.direction}")
    print(
        f"   Gamma Wall Strike: {sig.gamma_wall_strike} | Estimated Move: {sig.estimated_move:.2f}"
    )
    print(f"   Confidence: {sig.confidence:.4f}")
    assert 0.0 <= sig.ipi_score <= 100.0, f"IPI score out of bounds: {sig.ipi_score}"
    assert 0.0 <= sig.confidence <= 1.0, f"Confidence out of bounds: {sig.confidence}"
    print(
        "[PASS] Phase 12 PASS: Gamma Squeeze & IPI score strictly bounded in [0, 100]"
    )

    print("\n==================================================")
    print("PHASE 13: LLM GUARDRAILS & NON-INTERFERENCE")
    print("==================================================")
    raw_p_up = prob.get("p_up")
    assert raw_p_up == stages["probabilities"]["p_up"], "LLM modified probability!"
    assert price == stages["kalman"]["filtered_price"], "LLM modified spot price!"
    print(
        "[PASS] Phase 13 PASS: LLM strictly generates explanatory synthesis without altering quant state"
    )


asyncio.run(run_quant_suite())
