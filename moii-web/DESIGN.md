# Design System Specification: The Synthetic Ether

## 1. Overview & Creative North Star

**Creative North Star: The Synthetic Ether**
This design system moves away from the rigid, "boxed-in" utility of traditional SaaS and towards a fluid, immersive environment. It treats the interface not as a series of flat containers, but as a digital atmosphere. By leveraging high-contrast typography scales, intentional asymmetry, and depth through light rather than lines, we create a high-end, futuristic experience specifically tailored for the high-performance environment of internet cafes.

The system breaks the "template" look by utilizing overlapping glass layers and a "Neon-Aura" hierarchy. Elements should feel like they are floating in a deep, pressurized space—organized but kinetic.

---

## 2. Colors & Surface Logic

The palette is rooted in the deep void of `#0c1322`, using light as the primary navigational tool.

### The "No-Line" Rule
**Explicit Instruction:** Designers are prohibited from using 1px solid borders for sectioning or structural division. Boundaries must be defined solely through background color shifts.
*   **Example:** A `surface-container-low` (`#141b2b`) sidebar sitting against a `background` (`#0c1322`) main area. The contrast is felt, not drawn.

### Surface Hierarchy & Nesting
Treat the UI as a series of physical layers. Use the `surface-container` tiers to create "nested" depth:
*   **Base:** `surface` (#0c1322) - The deepest layer.
*   **Level 1 (Sections):** `surface-container-low` (#141b2b) - Large layout areas.
*   **Level 2 (Cards/Modules):** `surface-container` (#191f2f) - Content groupings.
*   **Level 3 (Interactive/Popovers):** `surface-container-highest` (#2e3545) - Floating elements.

### The "Glass & Gradient" Rule
To achieve the signature "Synthetic Ether" look, floating elements (modals, dropdowns, tooltips) must use **Glassmorphism**:
*   **Background:** `surface-variant` (#2e3545) at 60% opacity.
*   **Blur:** `backdrop-filter: blur(12px)`.
*   **Border:** A "Ghost Border" using `outline-variant` (#464554) at 20% opacity.

### Signature Textures
Main CTAs and Hero accents must utilize a dual-tone gradient:
*   **Primary Gradient:** `primary` (#c0c1ff) to `secondary` (#d0bcff).
*   **Interaction Glow:** Use `primary-container` (#8083ff) as a soft radial glow behind key interface drivers to simulate "neon bleed."

---

## 3. Typography: Editorial Kineticism

We use **Inter** as a high-performance sans-serif, paired with a massive scale contrast to create an editorial feel.

*   **Display (LG/MD):** Used for AI-generated insights and major headers. These should feel authoritative. Use `letter-spacing: -0.02em` for a tighter, premium look.
*   **Headline (SM):** The workhorse for section titles. Always use `on-surface` (#dce2f7).
*   **Title (MD/SM):** For card headings. Bold weight to ensure legibility against dark backgrounds.
*   **Body (MD):** The primary reading font. Use `on-surface-variant` (#c7c4d7) to reduce eye strain in dark internet cafe environments.
*   **Label (SM):** Monospace-adjacent sizing for technical metadata (PC numbers, session time).

---

## 4. Elevation & Depth

### The Layering Principle
Depth is achieved by "stacking" tones. Place a `surface-container-lowest` card on a `surface-container-low` section. This creates a soft, natural "recessed" or "lifted" look without traditional shadows.

### Ambient Shadows
When an element must "float" (e.g., an AI chat bubble):
*   **Blur:** 32px to 64px.
*   **Opacity:** 8%.
*   **Color:** Use the `primary` token (#c0c1ff) rather than black to mimic the way light travels through a dark neon space.

### The "Ghost Border"
If accessibility requires a container edge, use the `outline-variant` token at **15% opacity**. This provides a "hint" of an edge that disappears into the background, maintaining the "Ether" aesthetic.

---

## 5. Components

### Buttons: The Kinetic Drivers
*   **Primary:** A vibrant gradient from `#6366F1` to `#8B5CF6`. No border. `border-radius: md` (0.75rem). Use a subtle `inner-shadow` (white at 10%) on the top edge to give it a "3D glass" tactile feel.
*   **Secondary:** `surface-container-highest` background with a `Ghost Border`. Text in `primary-fixed`.
*   **Tertiary:** Ghost style. No background, no border. Transitions to `surface-bright` on hover.

### Cards: The Data Vessels
*   **Rule:** Forbid divider lines.
*   **Separation:** Use `spacing-6` (1.5rem) or `surface` shifts to separate content.
*   **Visual Soul:** Every primary card should have a 1px "Neon Path"—a top-border gradient that is only 20% of the card's width, centered, acting as a decorative light strip.

### AI Input Fields
*   **Style:** `surface-container-lowest` background. 
*   **Active State:** The `Ghost Border` increases opacity to 40% and gains a subtle `on-primary-container` outer glow.
*   **Typography:** Use `body-lg` for active typing to feel impactful.

### Status Chips (Internet Cafe Metrics)
*   **Design:** Pill-shaped (`rounded-full`). 
*   **Visual:** Use `tertiary-container` for "Available" and `error-container` for "Occupied." Use a high-vibrancy "dot" indicator next to the text.

---

## 6. Do’s and Don’ts

### Do
*   **DO** use whitespace as a separator. If you think you need a line, use an 8px gap instead.
*   **DO** use overlapping elements. Let an AI avatar slightly break the "box" of a card to create 3D depth.
*   **DO** use `backdrop-blur` on all overlays to maintain the "Synthetic Ether" atmosphere.

### Don't
*   **DON'T** use pure black (#000000). It kills the depth. Use the `surface` token (#0c1322).
*   **DON'T** use 100% opaque borders. They create "visual noise" and break the futuristic flow.
*   **DON'T** use standard "drop shadows." Only use diffused ambient light glows.
*   **DON'T** crowd the UI. In a gaming/cafe context, the user’s cognitive load is already high. Give the data room to breathe.

---

## 7. Signature Interactive Detail: The Particle Trail
When a user interacts with a primary action, a subtle particle "dust" (using `primary` color tokens) should briefly emanate from the component's center, reinforcing the "high-tech AI" narrative of the assistant.