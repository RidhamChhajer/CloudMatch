---
version: alpha
name: CloudMatch Task Studio
description: A guided multi-cloud workspace with quiet frosted surfaces and explicit execution readiness.
colors:
  primary: '#8DB9F0'
  background: '#E9E8F8'
  accent: '#F5B69E'
  surface: '#FFFFFF'
  ink: '#23324B'
  muted: '#58657D'
typography:
  display:
    fontFamily: 'Manrope, system-ui, sans-serif'
  body:
    fontFamily: 'Source Sans 3, system-ui, sans-serif'
  mono:
    fontFamily: 'ui-monospace, monospace'
rounded:
  DEFAULT: '14px'
  panel: '26px'
spacing:
  page-max: '1320px'
  section-gap: '24px'
components:
  button:
    height: '44px'
    backgroundColor: '{colors.accent}'
    textColor: '{colors.ink}'
  panel:
    rounded: '26px'
    backgroundColor: '{colors.surface}'
  metadata:
    textColor: '{colors.muted}'
---

# CloudMatch Task Studio

## Overview

The user selected concept B on 2026-11-11. Product register: developers and small engineering teams running finite container jobs. The signature is a restrained glass cloud-routing illustration beside an upload, split, compare and explicit allocation flow, not a marketing hero. English interface; dates use the browser's locale with explicit timezone descriptions where necessary. No Japan-specific business flows.

## Colors

Runtime CSS in `app/globals.css` is canonical (mapping model B). The frontmatter mirrors `--powder`, `--lavender`, `--peach`, `--surface`, `--ink`, and `--muted`. Ink stays dark on translucent white panels. Peach identifies committing actions, powder identifies selection, lavender provides the canvas. Success, warning and error use labeled semantic treatments, never color alone.

## Typography

Self-hosted Manrope for headings and Source Sans 3 for body and controls. System monospace for technical values. Sizes: 32px page heading, 22px section heading, 18px card heading, 16px body, 13px metadata. No remote runtime font dependency.

## Layout

Top navigation: Overview, New task, Jobs, Cloud connections, Settings. Overview owns metrics. New task defaults to a container image and run settings, with repository builds and registered dataset programs as explicit source choices; task detail owns generated dependencies, cloud comparisons, explicit approval and integrated output. A job detail replaces the form instead of appearing beside an unrelated blank form. Scheduling and process migration are removed from this distributed MVP. Desktop content has a 1320px maximum; grids stack below 850px. Mobile navigation wraps without hiding actions. Task summaries are bounded to the latest 100 with search in the URL; retained assets use explicit cursor-based Load more.

## Elevation & Depth

Opaque-enough white glass over a quiet pastel canvas, thin light borders and small cool shadows. Text and data never blur. The routing art is decorative and never carries the only instruction. Reduced-motion users receive immediate state changes.

## Shapes

Panels use 26px corners; controls use 14px. No nested decorative cards without a functional grouping. Controls have at least 44px height.

## Components

Reuse Button, Radix Select and Table. App-owned Radix Dialog handles costly-run, cancellation and unsaved-edit confirmation. Field labels, help and inline errors share the Field owner. Lucide icons retain labels, consistent 18px strokes and no generated raster icons. Global focus and scrollbar styles apply to all app-owned surfaces. Body copy names user actions; unsupported capabilities have explanatory states rather than false controls.

## Do's and Don'ts

- Do guide the next meaningful action in every empty or unavailable state.
- Do distinguish configured accounts, checked access and enabled execution.
- Do preserve provenance, estimates and original audit history.
- Do not show a 100/100 winner when there is only one eligible destination.
- Do offer bounded private assets and generated supported workflows with combined outputs; never imply arbitrary-program splitting, complete missing-cost evidence or GPU acceptance.
- Do not store API keys in URLs or persistent browser storage.
