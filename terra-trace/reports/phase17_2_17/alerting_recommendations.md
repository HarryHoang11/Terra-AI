# Phase 17.2.17 — Alerting & Monitoring Recommendations

## 1. Executive Summary

This document specifies automated alerting rules and thresholds for Google Cloud Monitoring and Prometheus/Grafana to ensure early detection of availability degradation, security anomalies, and resource saturation.

---

## 2. Priority Alerting Matrix (P1 / P2 / P3)

| Alert Name | Severity | Condition / Threshold | Window | Notification Channel | Remediation Action |
|---|---|---|---|---|---|
| **Service Down (Liveness Probe Failed)** | **P1 (Critical)** | HTTP status $\ge 500$ or timeout on `/health/live` for > 3 consecutive checks | 1 minute | PagerDuty / On-call SMS | Container auto-restart; inspect OOM / panic logs |
| **High Error Rate (HTTP 5xx)** | **P1 (Critical)** | HTTP 5xx responses $> 1.0\%$ of total traffic | 5 minutes | PagerDuty | Roll back deployment revision; inspect error trace |
| **Database Connection Starvation** | **P2 (High)** | Active DB connections $> 80\%$ of `max_connections` (80/100) | 3 minutes | Slack Alert Channel | Inspect long-running transactions; scale Cloud SQL tier |
| **P95 Latency Degradation** | **P2 (High)** | Verification P95 latency $> 1,500\text{ ms}$ | 5 minutes | Slack Alert Channel | Check database lock contention or vector index bloat |
| **Circuit Breaker Tripped** | **P2 (High)** | Circuit breaker status == `OPEN` (Gemini API failure) | Immediate | Slack Alert Channel | Verify Gemini API status; ensure offline fallback is serving |
| **Tenant Access Anomaly** | **P1 (Critical)** | Repeated requests with blank or unauthenticated tenant IDs | 5 minutes | Security Operations Center (SOC) | Block offending IP / API key at Cloud Armor |
| **Container Memory Warning** | **P3 (Medium)** | Container memory usage $> 85\%$ of limit (3.4 GB / 4.0 GB) | 10 minutes | Slack Engineering Channel | Review memory profile; prepare memory limit bump |

---

## 3. Recommended Prometheus AlertRule Snippet

```yaml
groups:
  - name: terra-trace-alerts
    rules:
      - alert: TerraTraceHighErrorRate
        expr: (sum(rate(http_requests_total{status=~"5.."}[5m])) / sum(rate(http_requests_total[5m]))) * 100 > 1.0
        for: 2m
        labels:
          severity: critical
        annotations:
          summary: "Terra Trace 5xx error rate exceeds 1%"
          description: "Staging/Production error rate is currently {{ $value }}%."
```
