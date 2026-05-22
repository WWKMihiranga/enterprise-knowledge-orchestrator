"""Generate small synthetic PDFs about supply chain for RAG testing."""
from __future__ import annotations

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

OUTPUT_DIR = Path(__file__).resolve().parents[3] / "sample_data" / "pdfs"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

DOCUMENTS = {
    "supply_chain_q3_asia.pdf": [
        "Q3 2025 Asia Supply Chain Status Report",
        "Shanghai port congestion delayed approximately 14% of inbound shipments during Q3 2025, with average delays of 8.2 days. The congestion was primarily driven by typhoon disruptions in August and reduced terminal labor availability.",
        "Singapore transshipment hub reported a 9% reduction in throughput due to staffing shortages and an increase in inspections of electronics cargo.",
        "Japan-bound electronics components saw lead times increase from 21 days to 34 days, with semiconductors and memory modules most affected.",
        "Mitigation: alternate routing through Busan, South Korea reduced delays by 22% for affected SKUs. Air freight was used selectively for high-margin enterprise CRM hardware components.",
        "Outlook: Q4 2025 is expected to remain challenged in Singapore until staffing normalizes in December.",
    ],
    "supply_chain_q3_europe.pdf": [
        "Q3 2025 European Logistics Update",
        "Rhine river low water levels reduced barge capacity by 18%, impacting bulk chemicals and steel delivery to inland Germany.",
        "UK port strikes at Felixstowe added 3-5 days to container clearance in August, with a backlog peaking at 14,000 TEU.",
        "Overall European delivery performance: 91% on-time, down from 94% in Q2. Germany was the most reliable major market at 95% on-time.",
        "Recommendation: build 30-day safety stock for Germany-sourced finished goods through Q1 2026.",
    ],
    "supply_chain_risk_outlook.pdf": [
        "Supply Chain Risk Outlook 2025",
        "Top risks identified for the remainder of 2025: geopolitical tension affecting Red Sea routing, energy price volatility, and semiconductor shortages affecting analytics modules.",
        "Regional risk index: Asia 7.2/10, Europe 5.8/10, Americas 4.3/10. Asia's score reflects port congestion and political risk in key shipping corridors.",
        "Recommendation: dual-source critical components within 12 months. Prioritize the AI Analytics Module supply chain given Singapore exposure.",
        "Long-term: nearshoring of Tier-1 suppliers to Mexico continues to gain traction for North American demand.",
    ],
}

styles = getSampleStyleSheet()


def main() -> None:
    for filename, paragraphs in DOCUMENTS.items():
        path = OUTPUT_DIR / filename
        doc = SimpleDocTemplate(str(path), pagesize=letter)
        flow = []
        for i, text in enumerate(paragraphs):
            style = styles["Title"] if i == 0 else styles["BodyText"]
            flow.append(Paragraph(text, style))
            flow.append(Spacer(1, 12))
        doc.build(flow)
        print(f"wrote {path}")
    print(f"\nTotal: {len(DOCUMENTS)} PDFs in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
