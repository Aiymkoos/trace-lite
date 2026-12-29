# TRACE Lite · Evidence workspace

Mode: Operate. Users examine transfers, review risk signals, follow money over time and inspect accounts. The tool supports human review; a risk score is not a verdict.

## Design decisions
- Keep the existing Streamlit workflow and all JS hooks, IDs, data contracts and native controls.
- Let transaction graphs and evidence lead. Remove ornamental rosettes, neon halos and perpetual invitation effects from the workspace.
- Blue is the active action/selection; red is high risk, amber is medium risk, green is past/low, purple is hypothetical or wallet context. Keep textual risk labels.
- Use the existing self-hosted Onest for UI and IBM Plex Mono for timestamps/identifiers. Keep figures tabular. 
- Separate the graph and chronology with a narrow gap, use restrained full borders, and stack them on small screens. Use real graph data instead of decorative chart placeholders.
- Maintain night and day palettes for different viewing conditions. Keyboard focus uses a visible two-pixel outline; reduced-motion preference disables decorative effects.
- Shared workspace styles: ui/static/workbench.css. Native Streamlit shell: ui/static/workbench_shell.css. No external frontend dependencies.

## Review
Manual source-level review against Impeccable Operate and craft-floor guidance. Visual/browser verification and automated regression tests should be run on the actual deployed or local application before release.