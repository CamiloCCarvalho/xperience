---
name: xperience-ui
description: >-
  Usar sempre que criar ou alterar páginas, menus, cards, seções ou
  subseções no Xperience, nas telas públicas e autenticadas.
---

# UI do Xperience

Leia e siga [docs/design-system.md](../../../docs/design-system.md) antes de criar ou alterar página, menu, card, seção ou subseção.

## Regras obrigatórias

- Reutilize os tokens de `base_static/global/css/global_style.css`: `--green-*`, `--color-*` e `--xp-*`. Não repita hexadecimal quando o token já existe.
- Mantenha a identidade atual: tema escuro, destaque verde, header e footer já existentes. Não redesenhe a página nem troque a estrutura só por estilo.
- Página pública estende `global/public/public_page.html` e inclui o header e o footer públicos.
- Página de conteúdo público usa `.public-info-page`, `.public-info-hero` e cards `.auth-panel`.
- Página autenticada usa o template base da área, `header.header`, `main.main` e cards `spaceon-card` ou o shell de abas já existente.
- Item ativo do menu usa a classe `active`. Não use `style` inline para cor e peso do link.
- Botão principal usa `btn-primary`, `header-auth-btn` ou a classe de botão já existente naquela tela.
- Campo de texto segue `.auth-form` ou o CSS da página autenticada. Radio e checkbox ficam compactos e não herdam largura nem altura de campo de texto.
- Preço de plano permanece em uma linha. O rádio do card de plano fica pequeno, à direita.
- Seção autenticada usa o card e o header da área (`q1-card-header` ou `dash-header`). Subseção usa título `h3` dentro do card.
- Respeite os breakpoints do design system. Grade de conteúdo público vira uma coluna até `820px`. Não deixe largura fixa estourar a tela.
- CSS novo de uma área vai no arquivo daquela área. Não duplique em `style.css` regra que já existe em `public_pages.css`, `spaceon.css`, `spaceon_dashboard.css`, `admin_time_tracking_home.css`, `mural_board.css` ou `workspaces.css`.
- Ao mudar CSS referenciado com `?v=`, incremente a versão no template.
- Lista admin, modal de edição, submenu em abas e botão de informação do card seguem as skills específicas já existentes, além deste padrão visual.
