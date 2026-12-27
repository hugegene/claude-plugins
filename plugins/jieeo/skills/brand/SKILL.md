---
name: brand
description: The jieeo brand colors (purple, cyan and yellow on white), with their exact color codes, the jieeo logo files, and how to apply them. Use whenever something is designed, styled, restyled or recolored for jieeo or for anything under the jieeo name, such as jieeostocks or jieeodesign — a web page, landing page, app screen, logo, icon, slide deck, document, chart, social image, email or video card. Use it too when the user only says "jieeo branding", "jieeo colors", "on brand" or "our brand colors" in a jieeo project, without asking for a palette. Read it before choosing any color for such work, so the exact color codes are used and not guessed.
---

# jieeo brand colors

The jieeo brand is three colors on white. Take the color codes from this file, as
written. Do not sample them from a screenshot or picture of the brand, and do not
approximate them from memory: a screenshot of the same header read purple as `#4B167D`
and cyan as `#35B9DB`, close enough to look right and wrong enough to drift further
with every copy.

## The four colors

| Color | Code | RGB | What it is for |
|---|---|---|---|
| Purple | `#4C157D` | 76, 21, 125 | The main brand color. Headings, the wordmark, primary buttons, links, icons. |
| Cyan | `#25B9DB` | 37, 185, 219 | The second color. Bands, shapes, illustrations, large accents. |
| Yellow | `#FCC316` | 252, 195, 22 | The highlight. Small amounts: an underline, a badge, one detail that should catch the eye. |
| White | `#FFFFFF` | 255, 255, 255 | The background. Most of any surface. |

## How much of each

White carries the page, purple does the talking, cyan supports, yellow is the spark.
In the header these colors come from, white is about 90% of the area and purple is the
only color used for words; cyan and yellow appear in the logo, in a thin three-color
stripe across the top, and as a highlighter mark behind one line of text.

A picture of that header is bundled with this skill, at
`${CLAUDE_SKILL_DIR}/assets/jieeocolors.png`. Look at it when you want to see how the
colors balance on a page. It shows the termos header, so take from it the proportions
and the two signature details below, not its logo or wording, and still take every
color code from this file.

Keep that order of quantity: white, then purple, then cyan, then yellow. A design where
cyan or yellow covers more than purple stops reading as jieeo. So does one where all
three are used in equal blocks everywhere; the stripe is the one place they sit side by
side as equals.

## Which color can sit on which

Cyan and yellow are light colors. They work as fills and fail as text on white. The
contrast ratios below are measured (4.5 : 1 is the usual minimum for body text, 3 : 1 for
large text and for shapes that carry meaning).

| Foreground | Background | Contrast | Use it for |
|---|---|---|---|
| Purple | White | 12.3 : 1 | Any text, any size |
| White | Purple | 12.3 : 1 | Any text, any size |
| Purple | Yellow | 7.6 : 1 | Text on a yellow badge or highlight |
| Purple | Cyan | 5.3 : 1 | Text on a cyan band or button |
| Yellow | Purple | 7.6 : 1 | Text or icons on a purple panel |
| Cyan | Purple | 5.3 : 1 | Text or icons on a purple panel |
| Cyan | White | 2.3 : 1 | Fills and decoration only, never text or thin lines |
| Yellow | White | 1.6 : 1 | Fills and decoration only, never text or thin lines |
| White | Cyan or yellow | 2.3 : 1 or 1.6 : 1 | Do not use. Put purple text on cyan and yellow instead |

The short version: words are purple on light backgrounds and white on purple; when a
cyan or yellow shape needs a label, the label is purple.

## Signature details

Two details from the original header are worth reusing, because they make a page
recognizable as jieeo with very little color:

- **The stripe.** A thin bar across the top of the page, purple then cyan then yellow.
  ```css
  background: linear-gradient(90deg, #4C157D 0 33.34%, #25B9DB 33.34% 66.67%, #FCC316 66.67%);
  ```
- **The highlighter.** Yellow at 60% strength behind the lower part of a line of purple
  text, like a marker pen.
  ```css
  background: linear-gradient(transparent 60%, rgba(252, 195, 22, 0.6) 60%);
  ```

## The logo

The name "jieeo" comes from the Hokkien word "jio", which means asking people to join
along. The logo draws the gesture that goes with it: a closed fist with the index
finger raised and curled, pointing at someone and beckoning them over. It is a round
emblem, like a seal: a purple disc inside a thin white ring, a solid band of color
around the ring that reaches the edge of the emblem, and in the centre of the disc the
hand drawn in white lines of one even thickness. It is a closed fist with the index
finger up, and each part of it is a letter of the name, turned:

- **j**, upside down, is the index finger: the stem stands up and the hook curls over
  at the top.
- **e**, turned a quarter turn onto its side, is the first knuckle, and a second **e**
  the same way is the second knuckle. The bar of each e is the crease of the finger.
- **o** is the third knuckle.
- **i**, lying on its side and drawn without its dot, is the thumb folded across the
  fist.

The line down the right side and the two lines at the bottom are the edge of the fist
and the wrist, rising from the ring.

The band around the ring is cyan on its left half and yellow on its right half: two
sides meeting to make one circle, the one who asks and the one who joins.

The colors are laid out the way they are in the termos logo in `jieeocolors.png`,
where a purple box sits on a cyan band and a yellow band with white between them:

- Cyan and yellow are solid bands, not thin lines. Each is about a tenth of the
  emblem; purple is about six tenths and white about two tenths.
- White keeps the three colors apart. The white ring separates the purple disc from
  the band, and a thin white gap separates cyan from yellow where the two halves meet,
  at the top and at the bottom. No two of purple, cyan and yellow touch.

Three files are bundled with this skill. Copy them into the project; do not redraw them.

| File | What it is | Use it for |
|---|---|---|
| `${CLAUDE_SKILL_DIR}/assets/jieeo-logo.svg` | The emblem alone, a round disc | App icon, favicon, avatar, any small or square space |
| `${CLAUDE_SKILL_DIR}/assets/jieeo-wordmark.svg` | The emblem followed by the name "jieeo" in purple letters | Page headers, slide title pages, anywhere the name must be read |
| `${CLAUDE_SKILL_DIR}/assets/jieeo-logo.png` | The same emblem as a picture, 1024 by 1024 pixels, see-through outside the disc | Places that do not take an SVG file, such as a profile picture on a social site |

- The wordmark's letters are purple, so it goes on white or on the tinted panel
  background `#F6F2FB`. On a purple or dark surface use the emblem alone.
- Leave clear space around the logo of at least a quarter of the emblem's width.
- Do not recolor, stretch, rotate or mirror it, do not fill in the hand, and do not
  swap or recolor the two halves of the band around the ring.
- The white ring and the white gaps are painted white, not left see-through, so the
  emblem looks the same on a purple or dark surface as it does on white.
- The letters of the wordmark are drawn shapes, not a typeface, so the file needs no
  font installed. They do not define a typeface for body text.
- Use an SVG file wherever it is accepted: it stays sharp at any size. The PNG is made
  from `jieeo-logo.svg`, so when the SVG changes, make the PNG again from it:
  ```bash
  python3 -c "import cairosvg; cairosvg.svg2png(url='jieeo-logo.svg', write_to='jieeo-logo.png', output_width=1024, output_height=1024)"
  ```
- For a product under the jieeo name that has its own icon, such as termos, keep that
  product's icon and use this logo for jieeo itself.

## Supporting shades

The brand is the four colors above. A real design also needs body text, borders and
quiet panels. Use these purple-tinted shades for those jobs and not plain grey, which
looks cold next to the purple.

| Job | Code |
|---|---|
| Body text | `#2A1A3D` |
| Secondary text | `#5B4B6E` |
| Tinted panel background | `#F6F2FB` |
| Border or divider | `#E6DDF1` |
| Purple, hovered or pressed | `#5E1F96` |
| Dark surface (dark mode, code or terminal blocks) | `#1C0F2E` |

On the dark surface, white, yellow and cyan are all readable as text (18.2 : 1, 11.2 : 1
and 7.8 : 1). Purple is not (1.5 : 1): there, use it for fills and borders only.

When a design needs more colors than these, such as a chart with many series, make
lighter and darker versions of purple, cyan and yellow before reaching for a new hue.
Bring in an outside color only for a meaning the brand colors cannot carry, such as red
for an error.

## Ready to paste

```css
:root {
  --jieeo-purple: #4C157D;
  --jieeo-cyan: #25B9DB;
  --jieeo-yellow: #FCC316;
  --jieeo-white: #FFFFFF;

  --jieeo-purple-hover: #5E1F96;
  --jieeo-text: #2A1A3D;
  --jieeo-subtext: #5B4B6E;
  --jieeo-tint: #F6F2FB;
  --jieeo-line: #E6DDF1;
  --jieeo-dark: #1C0F2E;
}
```

For a tool that takes a list and not CSS (a chart library, a slide theme, a design
file), give the colors in this order: purple, cyan, yellow.

## What this skill does not decide

It covers color and the logo. It defines no typeface for jieeo. If the project already
has one, use it; if it does not and the design needs one, ask the user before inventing
one.

If the project already defines its own color variables, keep its variable names and
make their values match the codes here. If its values differ from this file on purpose,
say so and ask which should win.
