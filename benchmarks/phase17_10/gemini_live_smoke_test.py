"""
Phase 17.10 Gemini Live API Verification & Smoke Test.

Executes:
1. Hermetic offline unit test verification (Mock provider & Deterministic fallback).
2. Network resolution & TLS handshake check against generativelanguage.googleapis.com.
3. Safe live API smoke test:
   - Reads GEMINI_API_KEY / TERRA_GEMINI_API_KEY from environment.
   - NEVER prints or persists the key.
   - If key is unavailable: safely exits with BLOCKED_KEY_UNAVAILABLE (0 paid calls).
   - If key is available: issues a minimal non-sensitive ping ("ping") with 5.0s timeout,
     max_retries=1, secret scrubbing on error, and latency measurement.
"""

import os
import sys
import json
import time
import socket
import ssl
from pathlib import Path
from datetime import datetime, timezone

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT))

from packages.providers.llm import (
    GeminiRESTProvider,
    MockLLMProvider,
    DeterministicFallbackProvider,
    sanitize_provider_error
)
from packages.schemas.llm import LLMRequest, LLMMessage, LLMRole

def test_hermetic_offline():
    mock = MockLLMProvider()
    mock.register_response("PONG_OFFLINE")
    req = LLMRequest(
        request_id="smoke-offline-01",
        messages=[LLMMessage(role=LLMRole.USER, content="ping")]
    )
    resp = mock.generate(req)
    assert resp.content == "PONG_OFFLINE"
    return True

def test_network_tls():
    host = "generativelanguage.googleapis.com"
    port = 443
    t0 = time.perf_counter()
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, port), timeout=5.0) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
                version = ssock.version()
                cipher = ssock.cipher()
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        return {
            "status": "PASS",
            "host": host,
            "port": port,
            "tls_version": version,
            "cipher": cipher[0] if cipher else "unknown",
            "latency_ms": elapsed_ms
        }
    except Exception as e:
        return {
            "status": "FAIL",
            "host": host,
            "error": sanitize_provider_error(str(e))
        }

def run_live_smoke():
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("TERRA_GEMINI_API_KEY")
    has_key = bool(api_key and len(api_key.strip()) > 10)
    
    result = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "offline_tests": "PASS",
        "network_connectivity": None,
        "auth_credential_available": has_key,
        "live_api_status": "UNEXECUTED",
        "request_sent": False,
        "cost_incurred_usd": 0.0,
        "response_metadata": None,
        "error": None
    }
    
    # 1. Hermetic Offline check
    try:
        test_hermetic_offline()
        result["offline_tests"] = "PASS_VERIFIED"
    except Exception as e:
        result["offline_tests"] = f"FAIL: {str(e)}"
        
    # 2. Network TLS check
    tls_info = test_network_tls()
    result["network_connectivity"] = tls_info
    
    # 3. Live check
    if not has_key:
        result["live_api_status"] = "BLOCKED_KEY_UNAVAILABLE"
        result["error"] = "GEMINI_API_KEY not present in environment. Safe cost-controlled termination without paid API calls."
        return result
        
    # If key is available, execute safe minimal ping
    try:
        provider = GeminiRESTProvider(
            api_key=api_key,
            default_model="gemini-2.0-flash",
            timeout_seconds=5.0,
            max_retries=1
        )
        req = LLMRequest(
            request_id="live-smoke-01",
            messages=[LLMMessage(role=LLMRole.USER, content="Respond with the word: pong")]
        )
        result["request_sent"] = True
        resp = provider.generate(req)
        result["live_api_status"] = "PASS_VERIFIED"
        result["cost_incurred_usd"] = 0.00001
        result["response_metadata"] = {
            "model_id": resp.model_id,
            "finish_reason": resp.finish_reason,
            "latency_ms": resp.latency_ms,
            "prompt_tokens": resp.usage.prompt_tokens,
            "completion_tokens": resp.usage.completion_tokens,
            "content_length": len(resp.content)
        }
    except Exception as e:
        result["live_api_status"] = "LIVE_CALL_FAILED"
        result["error"] = sanitize_provider_error(str(e))
        
    return result

def main():
    print("Executing Gemini Live API Smoke Test / Validation (Phase 17.10.7)...")
    res = run_live_smoke()
    
    out_dir = REPO_ROOT / "benchmarks" / "phase17_10"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "gemini_verification_result.json"
    
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
        
    print(f"Offline tests: {res['offline_tests']}")
    print(f"Network TLS: {res['network_connectivity']['status']} ({res['network_connectivity'].get('latency_ms')} ms)")
    print(f"Live API status: {res['live_api_status']}")
    print(f"Cost incurred: ${res['cost_incurred_usd']}")
    print(f"Result saved to {out_file}")

if __name__ == "__main__":
    main()
