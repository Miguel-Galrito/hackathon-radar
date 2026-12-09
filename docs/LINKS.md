# Links

## Fontes: termos e robots

- Devpost: [termos](https://info.devpost.com/terms) · [robots](https://devpost.com/robots.txt)
- Devfolio: [termos](https://devfolio.co/terms-of-use) · [robots](https://devfolio.co/robots.txt)
- Unstop: [termos](https://unstop.com/legal/terms-of-use) · [robots](https://unstop.com/robots.txt)
- Luma: [termos](https://luma.com/terms) · [robots](https://luma.com/robots.txt)
- MLH: [termos](https://www.mlh.com/terms) · [robots](https://www.mlh.com/robots.txt)

## Ferramentas

- [modernc.org/sqlite](https://pkg.go.dev/modernc.org/sqlite)
- [log/slog](https://pkg.go.dev/log/slog)
- [golangci-lint](https://golangci-lint.run/)
- [uv](https://docs.astral.sh/uv/)
- [ruff](https://docs.astral.sh/ruff/)
- [gitleaks](https://github.com/gitleaks/gitleaks)
- [RFC 9309: Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309)
- [RFC 9110 §10.2.3: Retry-After](https://www.rfc-editor.org/rfc/rfc9110#section-10.2.3)
- [BCE: taxas de câmbio de referência](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html)
- [SQLite: authorizer callback](https://www.sqlite.org/c3ref/set_authorizer.html) e [`sqlite3.Connection.set_authorizer`](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.set_authorizer)
- [gspread](https://docs.gspread.org/) e [Sheets API: batchUpdate](https://developers.google.com/sheets/api/reference/rest/v4/spreadsheets/batchUpdate)
- [Google Cloud: contas de serviço](https://cloud.google.com/iam/docs/service-account-overview)
- [GitHub Pages com Actions](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
- [OWASP: CSV/formula injection](https://owasp.org/www-community/attacks/CSV_Injection)
- [Wilson score interval](https://en.wikipedia.org/wiki/Binomial_proportion_confidence_interval#Wilson_score_interval)
- [Gemini: compatibilidade com a API da OpenAI](https://ai.google.dev/gemini-api/docs/openai)
- [Groq: compatibilidade com a OpenAI](https://console.groq.com/docs/openai)
- [GitHub Models: inferência](https://docs.github.com/en/github-models)
- [Ollama: API compatível com a OpenAI](https://github.com/ollama/ollama/blob/main/docs/openai.md)
- [Pydantic: validadores](https://docs.pydantic.dev/latest/concepts/validators/)

## Avaliação de extração com LLM (pesquisa de 9 dez 2026, D50)

- [Panickssery et al. 2024, LLM Evaluators Recognize and Favor Their Own Generations](https://arxiv.org/abs/2404.13076): auto-preferência do juiz; foi a razão para medir os lados na T3.
- [Zheng et al. 2023, Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena](https://arxiv.org/abs/2306.05685): vieses de posição e de auto-melhoria; trocar a ordem e ocultar a origem.
- [Thakur et al. 2024, Judging the Judges](https://arxiv.org/abs/2406.12624): reportar kappa, e não só a % de acordo.
- [Gao et al. 2023, Enabling LLMs to Generate Text with Citations (ALCE)](https://arxiv.org/abs/2305.14627): as citações das LLMs falham muitas vezes; daí a verificação por código.
- [google/langextract](https://github.com/google/langextract): a mesma ideia de ligar cada extração ao trecho de origem.
- [Geifman & El-Yaniv 2017, Selective Classification for Deep Neural Networks](https://arxiv.org/abs/1705.08500) e [Kamath et al. 2020, Selective QA under Domain Shift](https://arxiv.org/abs/2006.09462): cobertura × exatidão; a camada pós-LLM é um classificador seletivo.
- [Dwork et al. 2015, The reusable holdout](https://cis.upenn.edu/~aaroth/reusable.html): porque o teste tem um orçamento de utilizações.
- [Northcutt et al. 2021, Pervasive Label Errors in Test Sets](https://arxiv.org/abs/2103.14749): o erro do gold limita a exatidão que se consegue medir.
- [Brown, Cai e DasGupta 2001, Interval Estimation for a Binomial Proportion](https://projecteuclid.org/euclid.ss/1009213286): Wilson ou Jeffreys para n pequeno.
- [Dietterich 1998, Approximate Statistical Tests for Comparing Supervised Classification Learning Algorithms](https://web.engr.oregonstate.edu/~tgd/publications/dietterich-approximate-statistical-tests-nc1998.pdf) e [Miller 2024, Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640): testes pareados (McNemar) e potência.
- [Tam et al. 2024, Let Me Speak Freely?](https://arxiv.org/abs/2408.02442): formatos rígidos podem piorar o raciocínio; pôr a citação antes do valor no esquema (candidato a x4).
- [Wang et al. 2022, Self-Consistency](https://arxiv.org/abs/2203.11171): votação entre amostras, com o desacordo como sinal de abstenção.
