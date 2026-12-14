# research-repo-doc

[简体中文](README.md) · **English**

Coding agents can write large amounts of experimental code in just a few turns, but they rarely document it on their own. Patching this with ad-hoc prompts means re-specifying your requirements every time—and often leads to missed details or inconsistent structure.

`research-repo-doc` turns documentation into a **low-friction routine** at the end of every development cycle: one command consistently generates four structured documents (a run/verification guide, core methodology, data flow and code architecture), with support for **incremental syncing**, **code-doc auditing**, and on-demand polishing—so you stay in full control of your experiments after AI-heavy delivery.

## An example

I used gpt-6.3-astra to document facebookresearch/DiT, the official implementation of Diffusion Transformers.

The Chinese docs are in [`examples/DiT-docs/zh/`](examples/DiT-docs/zh/) and the English docs are in [`examples/DiT-docs/en/`](examples/DiT-docs/en/).

**Figure 1.** The [user guide](examples/DiT-docs/en/USER.md#command-line-reference) lists the type, default value and purpose of each option unique to `sample_ddp.py`.

![Command-line options for distributed sampling in DiT](assets/USER.en.png)

**Figure 2.** The [data flow guide](examples/DiT-docs/en/DATA_FLOW.md) traces a training step from images and class labels to model updates, logs and checkpoints.

<p align="center">
  <img src="assets/DATA_FLOW.en.png" width="250" alt="DiT training from loading images and labels through loss calculation, model updates and checkpointing">
</p>

## Installation

You'll need Python 3 and a coding agent that supports skills. Incremental updates also require Git.

If you have Node.js installed, run this command in your project directory and select your agent when prompted.

```bash
npx skills add xbky114/research-repo-doc
```

<details>
<summary>Install manually with Git</summary>

Run this command in Bash or PowerShell to clone the repository into your agent's skills directory. Replace `$HOME/.agents/skills/` if your agent uses a different path.

```bash
git clone https://github.com/xbky114/research-repo-doc.git "$HOME/.agents/skills/research-repo-doc"
```

</details>

Reload your agent's skills or start a new chat after installation.

## Usage

Start your agent at the root of your research project. Send the requests below in the chat. You can use English or Chinese.

### 1. Set up document locations

The first generation or sync sets up the layout automatically. You can initialize it separately to check where the four documents will go. Auditing or polishing existing docs requires no setup.

```text
$research-repo-doc Initialize research docs.
```

You'll see the paths for all four documents, which files the agent can reuse, and which it still needs to create. This step doesn't create or edit any project files.

You can keep your existing filenames and directories. To choose your own layout, specify the documentation directory or the path for an individual document when you initialize the docs.

### 2. Generate the docs

Once you've finished a round of development, send this request.

```text
$research-repo-doc Generate or update the docs based on the current code.
```

The agent fills in what's missing across the four documents and links to the other three guides from the README. If this is your first request in the repository, the agent automatically initializes the document layout before writing the docs.

You can specify a language in your request. Otherwise, the agent keeps the language of existing docs and writes new ones in the language of your request. Generation and updates skip Humanizer by default.

### 3. Update the docs

After the code changes, repeat the request above. The agent updates the affected sections in place and preserves content that's still accurate.

- To update **one document or section**, name it in your request. The agent leaves the rest untouched.
- To check and update **all four documents**, send `$research-repo-doc Full refresh`. The agent fills in gaps and corrects anything that no longer matches the code.

### 4. Request a polish

Ask for a polish during an update or name an existing document or section. Either of these requests invokes Humanizer.

```text
$research-repo-doc Sync the docs and polish the prose.
$research-repo-doc Make the quick start in the user guide sound more natural.
```

The agent uses `humanizer` for English and `humanizer-zh` for Chinese. By default, a standalone polish covers existing prose in the overview, data flow guide, and user guide. During a sync, it covers only new or revised prose in those three documents. To include the code structure guide, name it or ask to polish all four documents.

### 5. Audit the docs against the code

```text
$research-repo-doc Audit the docs.
$research-repo-doc Where do the docs disagree with the current implementation?
```

Both requests check all four documents against the source and effective configuration in your working tree, even when Git shows no changes since the last sync. The agent reports each discrepancy in chat with the relevant passage, code evidence, impact, and suggested correction. It also flags anything it couldn't verify. You can limit the audit to a specific document.

Audits leave files and sync records untouched by default. To apply corrections, ask `$research-repo-doc Audit and fix the docs.`


## Why this skill exists

The four recurring issues below explain why this skill splits project documentation into four dedicated files:

### 1. There's no clear guide to running experiments and checking the outputs

> "For Every Result, Keep Track of How It Was Produced."
>
> Geir Kjetil Sandve et al., [Ten Simple Rules for Reproducible Computational Research](https://journals.plos.org/ploscompbiol/article?id=10.1371/journal.pcbi.1003285), Rule 1

The commands for running an experiment often end up scattered across the chat, while parameter definitions and defaults are spread throughout the code. When I want to run the experiment myself, I have to piece everything back together.

The skill writes a user guide covering the environment and dependencies, the commands to run, a complete parameter reference, and how to check that the experiment produced all the expected outputs.

### 2. It's hard to tell whether the code does what I intended

> "The greatest value of a picture is when it forces us to notice what we never expected to see."
>
> John W. Tukey, [Exploratory Data Analysis](https://rewberl.github.io/nr592/resources/tukey1977preface.pdf#page=2)

Complex experiments often depend on inputs and constants defined in several places. The path the data takes through the program can be hard to follow.

The skill gives data flow its own guide and diagram. It shows the key transformations from input to output, one level above the source code. Users can see how the experiment works and decide what to change without reading every implementation detail. Agents can follow the same path to the relevant code.

### 3. A new agent has to learn the project all over again

> "It’s harder to read code than to write it."
>
> Joel Spolsky, [Things You Should Never Do, Part I](https://www.joelonsoftware.com/2000/04/06/things-you-should-never-do-part-i/)

The code structure guide serves a similar purpose to `AGENTS.md`. It describes what each module does, which modules call one another, and which interface constraints matter. An agent in a new chat can read the guide and get started without scanning the entire codebase.

### 4. The README tries to cover too much

> "…a wealth of information creates a poverty of attention…"
>
> Herbert A. Simon, [Designing Organizations for an Information-Rich World](https://gwern.net/doc/design/1971-simon.pdf#page=4)

Agents often mix research ideas, implementation details, and commands in the README. When you first open a repository or take over a project, you want to know **what problem it tackles** and **what method it uses**.

The skill keeps `README.md` focused on the research question and the method. It puts the technical details in the three guides above and links to them from the README (and AGENTS.md, if there is one).

### Five levels across four documents

The README presents the research question and the method together so readers can judge whether the experiment can answer the question. It links to three separate guides, each written for a specific purpose and audience.

| Level | Who it's for | What it covers | Default path |
| --- | --- | --- | --- |
| Concept | Users | The subject, research question, and goals | `README.md` |
| Method | Users | How the method works, its key steps, and how to evaluate it | `README.md` |
| Data flow | Users and agents | A diagram of the path from input to output, key transformations, and where fields come from | `docs/DATA_FLOW.md` |
| Code details | Agents | Core modules, where to make changes, call relationships, and interface constraints | `docs/CODE_STRUCTURE.md` |
| Usage | Users | Commands, a complete parameter reference, and output checks | `docs/USER.md` |