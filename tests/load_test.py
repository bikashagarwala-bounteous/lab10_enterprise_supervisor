from __future__ import annotations
import random
import time

from locust import HttpUser, between, events, task
from locust.env import Environment

SAMPLE_QUERIES = [
    "Analyze Q3 2024 sales performance and identify top 3 revenue drivers",
    "Summarize customer churn data and recommend retention strategies",
    "Compare this month revenue vs last month with percentage change",
    "Generate executive summary of operational KPIs for board meeting",
    "Identify anomalies in web traffic data for the past 30 days",
    "Analyze employee satisfaction survey results by department",
    "Review marketing campaign ROI and suggest budget reallocation",
    "Provide financial forecast for next quarter based on current trends",
]

USER_IDS = [f"user_{i:04d}" for i in range(100)]


class ReportUser(HttpUser):
    wait_time = between(3, 10)

    def on_start(self):
        self.user_id = random.choice(USER_IDS)
        self.session_id = f"load-{self.user_id}-{int(time.time())}"

    @task(weight=70)
    def generate_report(self):
        payload = {
            "query": random.choice(SAMPLE_QUERIES),
            "session_id": self.session_id,
            "user_id": self.user_id,
        }
        with self.client.post(
            "/report",
            json=payload,
            timeout=120,
            catch_response=True,
        ) as resp:
            if resp.status_code == 200:
                data = resp.json()
                if not data.get("final_report"):
                    resp.failure("Empty final_report in 200 response")
            elif resp.status_code == 429:
                resp.failure("Rate limited")
            else:
                resp.failure(f"HTTP {resp.status_code}: {resp.text[:100]}")

    @task(weight=20)
    def check_history(self):
        self.client.get(f"/history/{self.session_id}", timeout=5)

    @task(weight=10)
    def health_check(self):
        self.client.get("/health", timeout=3)


@events.test_stop.add_listener
def on_test_stop(environment: Environment, **kwargs):
    stats = environment.stats.total
    print("\n=== LOAD TEST SUMMARY ===")
    print(f"Total requests : {stats.num_requests}")
    print(f"Failures       : {stats.num_failures} ({stats.fail_ratio * 100:.1f}%)")
    print(f"Median latency : {stats.median_response_time:.0f} ms")
    print(f"P95 latency    : {stats.get_response_time_percentile(0.95):.0f} ms")
    print(f"RPS            : {stats.current_rps:.1f}")
