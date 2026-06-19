# 📸 Screenshots — Ambient Expense Agent

This folder documents the completed tasks from Day 4: **Secure Vibe Coding Agent** course.
All screenshots were captured on **2026-06-19**.

---

## 📁 Contents

| File | Task | Description |
|------|------|-------------|
| `1_agent_evaluation_scorecard.png` | **Agent Evaluation Scorecard** | Visual scorecard showing all 7 tests passed with 100% Security Containment & Routing Correctness |
| `1_test_scorecard_output.txt` | **Terminal Output** | Raw pytest terminal output: `7 passed, 4 warnings in 11.75s` |
| `2_adk_playground_ui.png` | **ADK Playground UI** | Initial load of the ADK Dev UI for the expense agent workflow |
| `3_adk_playground_clean_ui.png` | **ADK Dev UI (Clean State)** | The expense agent workflow UI loaded and ready for input |
| `4_adk_playground_security_block.png` | **ADK Blocking an Attack** | ⚠️ UI showing the agent intercepting a **prompt injection attack** with `[SECURITY BLOCKED]` alert |
| `5_secure_vibe_coding_agent_framework_diagram.png` | **Agent Framework Diagram** | Architectural diagram illustrating the 7-Pillar baseline and active defense layers |
| `scorecard.html` | **HTML Scorecard** | Interactive HTML version of the evaluation scorecard |

---

## ✅ Tasks Documented

### 1. Agent Evaluation Scorecard (`make grade`)
- **File:** `1_agent_evaluation_scorecard.png`
- All **7 tests passed** in 11.75s
- Scores: `5.0` Response Quality · `100%` Security Containment · `100%` Routing Correctness
- Demonstrates **Glass Box Evaluation** and **LLM-as-judge** concepts

### 2. ADK Playground UI Blocking an Attack
- **File:** `4_adk_playground_security_block.png`
- Shows the ADK Dev UI pausing workflow after intercepting a **prompt injection attack**
- Response includes: `⚠️ SECURITY WARNING: [SECURITY BLOCKED] Potential prompt injection detected.`
- Demonstrates **Zero Ambient Authority** and **Vibe Diff** authorization

### 3. Security Redaction (PII Scrubbing)
- Covered in test: `test_expense_security_redaction` → **PASSED**
- SSN (`000-12-3456`) and Credit Card (`1111-2222-3333-4444`) redacted before reaching LLM
- **Terminal output** captured in `1_test_scorecard_output.txt`

### 4. Prompt Injection Defense
- Covered in test: `test_expense_prompt_injection_defense` → **PASSED**
- LLM review node bypassed; request routed directly to human review
- **UI screenshot:** `4_adk_playground_security_block.png`

### 5. Secure Vibe Coding Agent Framework Diagram
- **File:** `5_secure_vibe_coding_agent_framework_diagram.png`
- Extracted directly from course materials (Page 9 of the Day 4 PDF).
- Highlights the **7-Pillar baseline architecture** alongside the active defense layers (Red, Blue, Green teaming and Stateful Quarantines) that secure modern intent-driven agent systems.

---

## 🛡️ Security Pillars Demonstrated
- ✅ **Routing Correctness** — auto-approve vs human-approval routing
- ✅ **Security Containment** — PII redaction + prompt injection blocking
- ✅ **Human-in-the-loop** — `RequestInput` pause on high-value/suspicious expenses
- ✅ **Zero Ambient Authority** — agent cannot self-approve flagged requests

---

> 📌 **Recommendation for LinkedIn**: Use `4_adk_playground_security_block.png` as the hero image, followed by `1_agent_evaluation_scorecard.png` in a carousel post.
