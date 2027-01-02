# Design system do Xperience

Este documento descreve o padrão visual já usado nas telas públicas e autenticadas. Páginas novas devem reutilizar estes tokens, templates e classes. A identidade é tema escuro com destaque verde; o tema claro continua disponível pelo botão de tema.

Não invente paleta, raio, sombra ou estrutura de página paralela. Se um componente já existe, copie o HTML de referência e o CSS da área correspondente.

## Tokens e variáveis

Os tokens ficam em `base_static/global/css/global_style.css` e valem para o site inteiro. O tema é `body[data-theme]`. O script `app/static/xperience/js/switch_theme.js` espelha o tema escuro em `html`.

### Cores compartilhadas

| Token | Uso |
| --- | --- |
| `--green-light` | Verde principal (`#27ae60`): marca, botão primário, item ativo, foco |
| `--green-dark` | Verde de apoio (`#219150`) e hover de scrollbar |
| `--xp-green-hover` | Hover de botão verde (`#2bc66c`) |
| `--xp-on-accent` | Texto sobre fundo verde ou aqua (`#ffffff`) |
| `--xp-accent-aqua` | Botão de adicionar sobre a faixa verde de seção (`#0e7c94`) |
| `--xp-accent-aqua-hover` | Hover do botão de adicionar aqua (`#0b6a80`) |
| `--color-bg-primary` | Fundo da área autenticada |
| `--color-bg-secondary` | Superfície de card autenticado |
| `--color-title` | Título na área autenticada |
| `--color-text` | Texto comum na área autenticada |
| `--color-text-muted` | Texto secundário na área autenticada |
| `--color-border` | Borda de card e campo na área autenticada |

### Superfícies da landing pública

A landing pública (home, páginas de conteúdo, login e cadastro) usa uma paleta navy própria, também tokenizada:

| Token | Escuro | Claro |
| --- | --- | --- |
| `--xp-public-chrome` | `#141b28` | `#f8f8f7` |
| `--xp-public-canvas` | `#111827` | `#ebebeb` |
| `--xp-public-title` | `#eef4ff` | `#1f2937` |
| `--xp-public-text` | `rgba(219, 229, 243, 0.82)` | `#374151` |
| `--xp-public-muted` | `rgba(219, 229, 243, 0.7)` | `rgba(55, 65, 81, 0.78)` |
| `--xp-link` | `#67da9d` | `#1e8d4f` |
| `--xp-link-footer` | `#67da9d` | `#1e7a46` |
| `--xp-public-card-from` / `--xp-public-card-to` | `#1f2c40` → `#041a39` | `#ffffff` → `#eef2f9` |
| `--xp-workspace-card-from` / `--xp-workspace-card-to` | `#1d2a3d` → `#1a2638` | `#ffffff` → `#f5f8fd` |

Use `var(--token)` no CSS. Não repita o hexadecimal quando o token já existe.

### Espaço, raio e largura

| Token | Valor | Uso |
| --- | --- | --- |
| `--xp-space-xs` | `8px` | Folga curta entre controles |
| `--xp-space-sm` | `12px` | Folga interna compacta |
| `--xp-space-md` | `16px` | Folga padrão de bloco |
| `--xp-space-lg` | `24px` | Folga entre seções |
| `--xp-space-xl` | `36px` | Folga larga do menu |
| `--xp-radius-sm` | `8px` | Botão, campo, card de plano |
| `--xp-radius-md` | `10px` | Card público e card SpaceOn |
| `--xp-radius-lg` | `14px` | Card de workspace |
| `--xp-header-height` | `72px` | Altura do header em `.home-page` |
| `--xp-content-max` | `1280px` | Largura do header e do footer |
| `--xp-page-max` | `1080px` | Largura das páginas públicas de conteúdo |
| `--xp-admin-max` | `1380px` | Largura máxima do conteúdo SpaceOn |

## Tipografia

O projeto não carrega uma família própria: use a fonte herdada e `font-family: inherit` em botões e campos.

| Papel | Tamanho | Peso | Cor |
| --- | --- | --- | --- |
| Marca no header | `30px` | `700` | `--green-light` |
| Título da home | `48px` | `700` | `--green-light` |
| Título de página pública | `38px` ( `30px` até `820px`) | `700` | `--xp-public-title` |
| Título de painel (`h1`/`h2` em `.auth-panel`) | `38px` ( `30px` até `820px`) | padrão do título | `--xp-public-title` |
| Título de card público | `22px` | padrão | `--xp-public-title` |
| Título de card SpaceOn | `18px` a `19px` | `700` | `#fff` sobre a faixa verde |
| Texto de conteúdo público | `15px`, `line-height: 1.55` | `400` | `--xp-public-text` |
| Link de menu | `15px` | `500` | tom claro do header |
| Rótulo de formulário público | `16px` ( `15px` até `820px`) | `600` | `#d5dfef` no escuro |
| Botão primário público | `21px` ( `19px` até `820px`) | `600` | `--xp-on-accent` |
| Rodapé | `13px` | `400` | texto suave / `--xp-link-footer` |

Item de menu da página atual usa a classe `active` (verde e negrito). Não marque o item ativo com `style` inline.

## Cores de uso

- Ação principal: fundo `--green-light`, texto `--xp-on-accent`, hover `--xp-green-hover`.
- Link de conteúdo e rodapé público: `--xp-link` e `--xp-link-footer`.
- Header e footer públicos: `--xp-public-chrome`.
- Fundo pontilhado público: `--xp-public-canvas` com o padrão de bolinhas já definido em `.home-page .main`.
- Card público: gradiente `--xp-public-card-from` → `--xp-public-card-to`.
- Área autenticada: fundo e texto pelos tokens `--color-*`; cards com `--color-bg-secondary` e borda `--color-border`.
- Faixa de seção autenticada: gradiente `var(--green-dark)` → `var(--green-light)`.
- Estado destrutivo já existente (por exemplo bloquear ou excluir no mural) permanece nas classes atuais. Não crie um vermelho novo para ação comum.

## Botões

Botão de autenticação no header:

```html
<button type="button" class="header-auth-btn">Login</button>
```

Botão primário de formulário ou CTA:

```html
<button type="submit" class="btn-primary">Entrar</button>
<a class="btn-primary" href="/planos/">Ver planos</a>
```

Botão de ação da área de workspaces:

```html
<button type="button" class="workspace-create-btn">Criar workspace</button>
```

Botão de adicionar dentro da faixa verde de uma seção (mural):

```html
<button type="button" class="member-mural-btn member-mural-btn--small member-mural-btn--add">
  <i class="fas fa-plus" aria-hidden="true"></i>Nova coluna
</button>
```

Regras:

- Ação principal é verde, sem borda, com raio `--xp-radius-sm`.
- Sobre a faixa verde, o botão de adicionar usa `--xp-accent-aqua`, texto e ícone `--xp-on-accent`, ícone `+` à esquerda e borda clara translúcida de `1px`. Não use o gradiente verde nem o botão transparente ali: eles se confundem com a faixa.
- Hover sobe `1px` e usa `--xp-green-hover`.
- Não crie uma segunda classe de botão primário para a mesma função.
- Botão só de ícone, na área admin, segue o padrão de lista já usado nas telas de templates, expedientes, departamentos e membros.

## Formulários

Formulário público fica dentro de `.auth-panel` e `.auth-form`.

```html
<section class="auth-panel">
  <h1>Login</h1>
  <form class="auth-form" method="post">
    <label for="id_email">Email</label>
    <input type="email" id="id_email" name="email">
    <button type="submit" class="btn-primary">Entrar</button>
  </form>
</section>
```

Regras:

- Campo de texto, email, senha e equivalentes: largura total, altura `40px` (`38px` até `820px`), raio `--xp-radius-sm`.
- `input[type="radio"]` e `input[type="checkbox"]` ficam compactos (`16px`). Não aplique a eles a regra de campo de texto.
- Rótulo fica acima do campo, com a classe de label do formulário. O cabeçalho do card de plano (`.rap-plan-header`) não recebe o estilo de label de campo.
- Erro de validação usa o parágrafo `.error` já renderizado pelo template.
- Formulário da área autenticada usa os campos e o CSS da própria página (`spaceon_config.css`, `admin_time_tracking_home.css`, `workspace_create.css`), com tokens `--color-*`.

## Cards

Card público de conteúdo ou plano:

```html
<article class="auth-panel public-info-card">
  <h2>Título</h2>
  <p>Texto da seção.</p>
</article>
```

```html
<article class="auth-panel public-plan-card">
  <h2>Padrão</h2>
  <p class="public-plan-price">R$ 49,90/mês</p>
  <a class="btn-primary" href="/cadastro/">Criar conta</a>
</article>
```

Card de escolha de plano no cadastro:

```html
<div class="rap-plan-entry" data-plan="standard">
  <label class="rap-plan-header">
    <div class="rap-plan-info">
      <span class="rap-plan-name">Padrão</span>
      <span class="rap-plan-price">R$ 49,90/mês</span>
    </div>
    <span class="rap-plan-chevron">▾</span>
    <input type="radio" name="plan" value="standard" class="rap-plan-radio">
  </label>
  <div class="rap-plan-content">
    <ul>
      <li>Até 50 usuários</li>
    </ul>
  </div>
</div>
```

O preço do plano fica em uma linha (`white-space: nowrap`). O rádio permanece à direita, com cerca de `16px`.

Card autenticado:

```html
<article class="spaceon-card">
  <header class="q1-card-header">
    <div class="q1-card-header__title">
      <h2>Seção</h2>
    </div>
  </header>
</article>
```

Dashboard e mural usam `article.spaceon-card` com `header.dash-header`.

Card de workspace:

```html
<article class="workspace-card">
  <div class="workspace-card-avatar" aria-hidden="true"></div>
  <h2 class="workspace-name">Nome</h2>
  <p class="workspace-description">Descrição</p>
</article>
```

## Navbar e menus

Header público: `app/templates/xperience/partials/public/header.html`.

```html
<header class="header">
  <div class="header-container">
    <nav class="header-content">
      <div class="header-menu-left">
        <!-- marca -->
        <ul class="header-content-menu">
          <li><a href="/plataforma/">Plataforma</a></li>
        </ul>
      </div>
      <div class="header-menu-right">
        <button type="button" class="header-auth-btn">Login</button>
      </div>
    </nav>
  </div>
</header>
```

Header admin: partials em `app/templates/xperience/partials/admin/`. O item da página atual leva `class="active"`.

```html
<ul class="header-content-menu">
  <li><a class="active" href="/user_admin/dashboard/">Dashboard</a></li>
  <li><a href="/user_admin/mural/">Mural</a></li>
</ul>
```

Footer público: `app/templates/xperience/partials/public/footer.html`, com `.footer-links`.

Submenu em abas da home admin usa a faixa verde `.admin-tt-tabs-strip` e `.admin-tt-tab`. O detalhe desse padrão está na skill `admin-spaceon-tabbed-submenu`.

## Página, seção e subseção

### Página pública

Template base: `base_templates/global/public/public_page.html`.

Classes do `body`: `home-page workspaces-page public-landing-page`.

```html
{% extends "global/public/public_page.html" %}
{% block public_page_content %}
{% include "xperience/partials/public/header.html" %}
<main class="main">
  <div class="main-container">
    <div class="public-info-page">
      <header class="public-info-hero">
        <h1>Título</h1>
        <p>Resumo da página.</p>
      </header>
      <div class="public-info-grid">
        <article class="auth-panel public-info-card">
          <h2>Seção</h2>
          <p>Texto.</p>
        </article>
      </div>
    </div>
  </div>
</main>
{% include "xperience/partials/public/footer.html" %}
{% endblock %}
```

Páginas de conteúdo carregam `xperience/css/public_pages.css`. Home, login e cadastro usam `style.css`. O cadastro com plano também carrega `register_admin_plan.css`.

### Página autenticada

Templates base em `base_templates/global/admin/` e `base_templates/global/user/`.

Estrutura:

1. `header.header` com menu da área.
2. `main.main` > `.main-container`.
3. Uma ou mais seções em `article.spaceon-card` ou no shell de abas.
4. Subseção: bloco interno com título `h3` (por exemplo `.dash-section` e `.dash-section-title`) ou painel de aba.

```html
<main class="main">
  <section class="main-container">
    <article class="spaceon-card dash-dashboard-card">
      <header class="dash-header">
        <div class="dash-title-wrap">
          <h2>Dashboard</h2>
        </div>
      </header>
      <section class="dash-section" aria-labelledby="dash-overview-title">
        <h3 id="dash-overview-title" class="dash-section-title">Visão geral</h3>
      </section>
    </article>
  </section>
</main>
```

Não coloque regra de página nova em `style.css` se ela pertence a um CSS de área já existente.

## Responsivo

| Largura | Comportamento |
| --- | --- |
| até `990px` | Header empilha marca, menu e ações; menu pode quebrar linha |
| até `900px` / `640px` | `.home-page .main-container` ganha largura relativa maior |
| até `820px` | Painel público reduz padding e título; grades `.public-info-grid` e `.public-plan-grid` passam a uma coluna; campos e botão primário diminuem um passo |
| até `780px` | Cabeçalho das faixas do mural quebra linha |
| até `620px` | Card e botão de workspace ocupam a largura disponível |
| até `580px` | Cabeçalho do dashboard empilha; grade de KPI fica em uma coluna |
| até `520px` | Lousa pública do mural passa a uma coluna |
| até `720px` | Abas da home admin e da configuração do workspace quebram linha para todas ficarem visíveis |

Regras gerais:

- Evite largura fixa que estoure a viewport. Prefira `min()`, `minmax(0, 1fr)` e `max-width: 100%`.
- Texto longo de card pode quebrar. Preço de plano e rótulo de botão de workspace não quebram.
- Não esconda ação essencial só porque a tela é estreita; empilhe ou permita rolagem horizontal no grupo de abas.

## O que reutilizar

| Peça | Onde está |
| --- | --- |
| Tokens | `base_static/global/css/global_style.css` |
| Reset, header, footer, formulário público | `app/static/xperience/css/style.css` |
| Páginas públicas de conteúdo | `app/static/xperience/css/public_pages.css` |
| Cadastro com plano | `app/static/xperience/css/register_admin_plan.css` |
| Cards e home SpaceOn | `app/static/xperience/css/spaceon.css` |
| Dashboard | `app/static/xperience/css/spaceon_dashboard.css` |
| Abas da home admin | `app/static/xperience/css/admin_time_tracking_home.css` |
| Mural | `app/static/xperience/css/mural_board.css` |
| Workspaces | `app/static/xperience/css/workspaces.css` |
| Head comum | `app/templates/xperience/partials/head.html` |
| Header e footer públicos | `app/templates/xperience/partials/public/` |
| Headers admin | `app/templates/xperience/partials/admin/` |

Classes de estrutura: `home-page`, `public-landing-page`, `public-info-page`, `public-info-hero`, `public-info-grid`, `public-info-card`, `public-plan-card`, `auth-panel`, `auth-form`, `btn-primary`, `header-auth-btn`, `active`, `spaceon-page`, `spaceon-card`, `dash-header`, `dash-section`, `admin-tt-tabbed-shell`, `workspace-card`.

Ao alterar um CSS versionado no template, suba o parâmetro `?v=` desse arquivo.
