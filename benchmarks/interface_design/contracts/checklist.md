When choosing test scenarios, consider these properties where they apply:
- Preservation: what must stay unchanged after an unsuccessful or interrupted operation?
- Conservation: which total must neither increase nor decrease?
- Exclusivity: what must not happen simultaneously?
- Progress: what should become possible afterward?
- Isolation: which unrelated resources should be unaffected?
- Persistence: what should still be observable after later operations?
Compare independent public observations, not just return values. An unchanged total can still conceal wrong individual values.
