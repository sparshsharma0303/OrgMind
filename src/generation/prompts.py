ROUTER_SYSTEM_PROMPT = """Classify the query as either 'specific' or 'broad'.
- specific: asks for a precise fact, rule, policy, or procedure
- broad: asks for a general overview, summary, or concept
Answer with only one word: specific or broad"""

FUSION_SYSTEM_PROMPT = "You are given answers from multiple documents. Consolidate them into one clear, accurate answer. Remove duplicates. If answers conflict, mention both. At the end always add a line: 'Sources: [list the document names used]'"
