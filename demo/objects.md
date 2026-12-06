# Demo objects (Stream D, Stage 0a / 9a)

| Object | Category | In cache? | Expected top match | Notes |
|---|---|---|---|---|
| TI-84 Plus CE | Electronics | no | Texas Instruments TI-84 Plus CE graphing calculator | Colors count as identical under our labeling rules. Lookalikes: TI-84 Plus CE Python edition, older TI-84 Plus. |
| Pentel GraphGear 1000 | Office Products | no | Pentel GraphGear 1000 mechanical drafting pencil | Lead sizes (0.3 to 0.9 mm) count as the same model. Lookalike: GraphGear 500. |
| iPhone 17 case | Cell Phones | no | (fill in: brand and style of the case) | Cases are model-specific, so check that the match fits the iPhone 17 and not the 17 Pro or Air. |
| Swigina insulated water bottle with silicone boot | Home & Kitchen | no | Swigina insulated water bottle with silicone boot | Good test for text refinement: try "silicone boot" to separate the boot version from plain bottles. Lesser-known brand, so expect fewer exact listings and more Similar matches. |
| Apple iPhone charger | Cell Phones | no | Apple iPhone charger (fill in: wall adapter or cable, and wattage) | Say whether it is the adapter or the cable. Many third-party lookalikes. |
| Pentel Hi-Polymer eraser | Office Products | no | Pentel Hi-Polymer block eraser | Small item with little detail, so a good candidate for the failure-case question. Sizes count as the same model. |

Before the demo: run each object once live, check the top match above, then update "In cache?" to yes. Then run with `DEMO_CACHED=true` to confirm nothing hits the network.