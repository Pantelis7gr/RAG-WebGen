# CompBuilder

CompBuilder is a retrieval-augmented website generator that turns natural-language prompts into static HTML pages. It uses Ollama models for planning and copy generation, ChromaDB for component retrieval, and deterministic templates for the final assembly.

Generated pages are written as standalone HTML files under `output/`, and runs are logged in `output/Benchmark.csv`.

## Features

- Generates landing pages and dashboard-style application pages
- Uses semantic retrieval to select relevant components from a local catalog
- Runs a feasibility gate before assembling unsupported requests are skipped
- Supports light and dark themes, accent colors, and brand icons
- Adds interactive components such as task boards, stock counters, and newsletter forms
- Saves each generated page with its source prompt
- Opens completed pages in the system browser
- Logs generation timing and token usage

## How It Works

The generator follows four stages:

1. **Retrieval** - searches the component and blueprint catalogs with ChromaDB and Ollama embeddings
2. **Planning** - checks whether the retrieved components can satisfy the prompt, then chooses a page type, theme, and section order
3. **Copy generation** - uses a Qwen or compatible Ollama chat model to fill component text slots
4. **Assembly** - combines verified HTML templates and JavaScript runtimes into a single page

## Requirements

- Windows
- Python 3.10 or newer
- [Ollama](https://ollama.com/)
- Internet access for the Tailwind browser runtime and optional remote images

The project expects at least these Ollama models:

- `qwen3:4b` - planning and text generation
- `nomic-embed-text` - semantic component retrieval

## Installation

Clone the repository and create a virtual environment:

```powershell
git clone https://github.com/Pantelis7gr/Rag.git
cd Rag
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Install the Ollama models:

```powershell
ollama pull qwen3:4b
ollama pull nomic-embed-text
```

Make sure the Ollama service is running before generating pages.

## Usage

### Batch generation

Add one or more website requests to `prompt.json`, then run:

```powershell
python main.py
```

The optional first argument is the prompt file, and the optional second argument is the Ollama model:

```powershell
python main.py prompt.json qwen3:4b
```

### Prompt format

`prompt.json` is a JSON array. Each entry needs a `website_name` and may include `html`, `style`, and `js` instructions:

```json
[
  {
    "website_name": "Valkyrie Robotics",
    "html": "Create a landing page for a robotics company with a hero section, three feature cards, and a signup form.",
    "style": "Use a dark theme with a rose accent.",
    "js": "The signup form should validate email addresses and show a confirmation message."
  }
]
```

### Generate a page from Python

```python
from pipeline import QwenPageGenerator

generator = QwenPageGenerator(model="qwen3:4b")
html, stats = generator.generate_page(
    user_prompt="Create a task management dashboard with a sidebar and an interactive task board.",
    title="TaskFlow",
    website_name="TaskFlow",
    open_browser=True,
)

print(stats["status"])
print(stats["output_dir"])
```

## Output

Generated pages are organized by model and website name:

```text
output/
  qwen3_4b/
    <website-name>_1/
      index.html
      prompt.json
  Benchmark.csv
```

The index file can be opened directly in a browser. Each output folder also contains the prompt used for that generation.

## Catalog

The UI catalog is stored in `catalog/catalog.json`. Each component defines:

- A unique component ID
- Landing-page or dashboard compatibility
- Structural role
- Search tags and description
- Companion components
- Text slots and hints
- Optional JavaScript runtime

Reference compositions are stored in `catalog/blueprints.json`. Retrieved blueprints are planning context rather than mandatory layouts.

Generated pages use the layouts in `templates/layouts/` and component HTML in `catalog/components/` or `catalog/interactive/`.

### Adding Custom Components

Users can extend the builder with their own components:

1. Add the component template to `catalog/components/` for a static component, or `catalog/interactive/` if it includes JavaScript.
2. Add the optional JavaScript runtime to `catalog/interactive/`.
3. Add the component entry to `catalog/catalog.json` using a unique `id` and matching template filename.

The catalog entry should describe the component, supported page types and roles, companions, text slots, and slot hints so the retrieval and planning stages can use it correctly.

## Benchmarks

Each successful or aborted run appends a row to `output/Benchmark.csv`. The file records model name, page type, prompt, retrieval and planned components, stage timings, token count, output location, status, and failure reason.

## Supported and Unsupported Requests

CompBuilder is designed for modular pages that can be assembled from catalog components. It can support common landing-page sections and dashboard task, table, and accordion interfaces.

Requests requiring unsupported functionality, such as:

- Custom application backends
- Payments or checkout processing
- Charts beyond built-in task progress
- Physics simulations
- Media editing
- Arbitrary custom page code

may be rejected by the feasibility gate.
