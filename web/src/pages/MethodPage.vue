<script setup lang="ts">
import Pipeline from '../components/Pipeline.vue'
import Reveal from '../components/Reveal.vue'
import SiteLayout from '../components/SiteLayout.vue'
import { FIELDS } from '../content/fields'
import { DECISIONS_URL, decision, REPO, RULES } from '../content/numbers'
import { href } from '../lib/links'

const TOC = [
  { id: 'pipeline', label: 'Pipeline' },
  { id: 'ranking', label: 'Ranking formula' },
  { id: 'competition', label: 'Predicting competition' },
  { id: 'extraction', label: 'LLM extraction' },
  { id: 'evaluation', label: 'How I evaluate' },
  { id: 'sources', label: 'Sources and terms' },
  { id: 'fields', label: 'Every field' },
]

const COMPETITION = [
  { label: 'Training data', value: '2,130 finished events (Topcoder 1,991, Hackster 139) with registrants and submissions' },
  { label: 'Split', value: 'Temporal: the 20% that ended last are the test set (426 events), used once' },
  { label: 'Model', value: 'LightGBM, L1 loss on the submissions/registrants ratio, weighted by registrants; 31 leaves, 39 trees' },
  { label: 'Result', value: 'MAE 8.60 submissions against 11.26 for the per-source median; difference −2.66, 95% CI [−5.25, −0.72]' },
  { label: 'Inference', value: 'Trees exported to JSON (181 KB, aggregates only) and evaluated in pure Python; max difference to LightGBM 1.7 × 10⁻¹⁶' },
  { label: 'Limits', value: 'Still off by 55% of the real submissions on average. Better than the median, not a precise forecast.' },
]

const ADOPTION = [
  'At least 100 human-checked items in the test set',
  '≥ 90% accuracy on the two fields that remove an event (is it a hackathon, eligibility), with the lower bound of the 95% Wilson interval ≥ 80%',
  '≥ 95% of quotes found in the source text, checked by code',
  '≤ 5% invalid responses; p95 latency ≤ 15 s; ≥ 95% coverage without running out of quota',
]
</script>

<template>
  <SiteLayout page="method">
    <Reveal class="site-w">
      <h1 class="text-display">How it works</h1>
      <p class="mt-4 text-copy text-fg-secondary">
        The short version: Go collects, SQLite stores, Python ranks. The longer version is below, with the number that
        justified each choice. The full log has
        <a :href="DECISIONS_URL" class="text-accent">every decision</a>, in Portuguese, with what it cost.
      </p>
      <nav aria-label="On this page" class="mt-6 flex flex-wrap gap-2">
        <a
          v-for="t in TOC"
          :key="t.id"
          :href="`#${t.id}`"
          class="rounded-xl bg-surface px-3 py-1 text-ui text-fg-secondary no-underline transition-colors duration-200 hover:bg-surface-raised hover:text-fg"
          >{{ t.label }}</a
        >
      </nav>
    </Reveal>

    <Reveal id="pipeline" class="site-w mt-20">
      <h2 class="text-title">Pipeline</h2>
      <p class="mt-2 mb-6 text-ui text-fg-secondary">
        Ingest is network, concurrency and parsing, so it is Go, with one HTTP client shared by every source: rate
        limits, robots.txt and retries live in one place. Extraction, evaluation and ML live in the Python ecosystem.
        The SQLite schema is the contract between them, so each side is tested on its own. The cost is two toolchains
        and two CI jobs. Migrations belong to Go and are never edited after they run.
      </p>
      <Pipeline />
      <p class="mt-6 text-meta text-fg-muted">
        Decisions <a :href="decision('D1')" class="hover:text-fg">D1</a>,
        <a :href="decision('D11')" class="hover:text-fg">D11</a>,
        <a :href="decision('D22')" class="hover:text-fg">D22</a>,
        <a :href="decision('D64')" class="hover:text-fg">D64</a>
      </p>
    </Reveal>

    <Reveal id="ranking" class="site-w mt-20">
      <h2 class="text-title">Ranking formula</h2>
      <p class="mt-4 rounded-lg bg-bg-subtle px-4 py-3 font-mono text-ui text-fg-secondary">
        score = prize € ÷ predicted submissions ÷ hours × CV factor × deadline factor
      </p>
      <p class="mt-4 text-ui text-fg-secondary">
        If everyone who submits had the same chance, prize ÷ submissions is the expected value per person, because
        team prizes split among members and the counts are of people. Dividing by hours makes a 3-hour event and a
        3-month contest comparable. The weights are choices, not measurements: only the predicted submissions are
        learned from data. Each factor is stored next to the score, which is how the ranking page can show "Why #N".
      </p>
      <p class="mt-3 text-meta text-fg-muted">
        Decisions <a :href="decision('D23')" class="hover:text-fg">D23</a>,
        <a :href="decision('D61')" class="hover:text-fg">D61</a>,
        <a :href="decision('D67')" class="hover:text-fg">D67</a>
      </p>
    </Reveal>

    <Reveal id="competition" class="site-w mt-20">
      <h2 class="text-title">Predicting competition</h2>
      <p class="mt-2 text-ui text-fg-secondary">
        Registrant counts overstate competition: many people sign up and never submit. I collected finished events
        from the sources whose terms allow it and that publish both numbers, and pre-registered the test before
        training.
      </p>
      <dl class="mt-6 divide-y divide-border">
        <div v-for="c in COMPETITION" :key="c.label" class="grid gap-1 py-3 sm:grid-cols-[8rem_1fr] sm:gap-4">
          <dt class="text-ui text-fg-muted">{{ c.label }}</dt>
          <dd class="text-ui text-fg">{{ c.value }}</dd>
        </div>
      </dl>
      <p class="mt-4 text-ui text-fg-secondary">
        For ML competitions the trees do not transfer (they predicted ~0.12; real ratios sit near 0.38), so those use
        the median ratio of past ML competitions, 0.336. Adding 233 Zindi competitions to the history did not beat
        this (D71), so nothing changed.
      </p>
      <p class="mt-3 text-meta text-fg-muted">
        Decisions <a :href="decision('D67')" class="hover:text-fg">D67</a>,
        <a :href="decision('D71')" class="hover:text-fg">D71</a>
      </p>
    </Reveal>

    <Reveal id="extraction" class="site-w mt-20">
      <h2 class="text-title">LLM extraction</h2>
      <p class="mt-2 text-ui text-fg-secondary">
        Eligibility, team size and hours live in free text. Gemini reads the cleaned page and returns JSON in a
        Pydantic schema, with a quote for every field. Code then looks for each quote in the text; a field whose
        quote is not there is dropped, so there is no value without proof. A deterministic layer of rules after the
        model fixes conventions the model keeps missing. Pages are re-sent only when their content hash changes.
      </p>
      <p class="mt-4 text-ui text-fg-secondary">
        My adoption rule, committed before the first model call:
      </p>
      <ul class="mt-3 space-y-2">
        <li v-for="a in ADOPTION" :key="a" class="grid grid-cols-[1rem_1fr] gap-x-3 text-ui text-fg-secondary">
          <span class="mt-2 size-1.5 rounded-full bg-fg-faint" aria-hidden="true" />{{ a }}
        </li>
      </ul>
      <p class="mt-4 text-ui text-fg-secondary">
        No candidate has passed it: eligibility reached 84% and 85% in two one-shot tests. That rule asks for four
        exact sub-fields, but the ranking only uses them to decide whether an event stays. So I committed a second
        rule about those decisions and tested it on 112 new events. It missed too: 88.3% correct against a bar of
        90%, and p95 latency of 16.6 s against 15 s.
      </p>
      <p class="mt-4 text-ui text-fg-secondary">
        Since 23 December 2026 the ranking uses it anyway. That is my override, not a pass: in the three tests it made
        98%, 90% and 88% of the ranking decisions correctly, against 89%, 74% and 67% for the rules it replaces, and
        it wrongly removed 1 event out of 344.
      </p>
      <p class="mt-3 text-meta text-fg-muted">
        Decisions <a :href="decision('D30')" class="hover:text-fg">D30</a>,
        <a :href="decision('D31')" class="hover:text-fg">D31</a>,
        <a :href="decision('D58')" class="hover:text-fg">D58</a>,
        <a :href="decision('D68')" class="hover:text-fg">D68</a>,
        <a :href="decision('D70')" class="hover:text-fg">D70</a>,
        <a :href="decision('D80')" class="hover:text-fg">D80</a>,
        <a :href="decision('D82')" class="hover:text-fg">D82</a>
      </p>
    </Reveal>

    <Reveal id="evaluation" class="site-w mt-20">
      <h2 class="text-title">How I evaluate</h2>
      <p class="mt-2 text-ui text-fg-secondary">
        I did not want to label hundreds of events by hand, and I did not want a model grading its own family
        unchecked. So two LLM judges (Claude Opus and Sonnet) label each test item blind, I decide only where they
        disagree, and agreement is reported with Cohen's κ: 0.97 on the 139 events my filter rejected, 1.00 on 197
        candidate duplicate pairs. The rule, the split and the commands are committed before any result, and a test
        set is used once; after that it becomes tuning data.
      </p>
      <p class="mt-3 text-meta text-fg-muted">
        Decisions <a :href="decision('D54')" class="hover:text-fg">D54</a>,
        <a :href="decision('D63')" class="hover:text-fg">D63</a>,
        <a :href="decision('D65')" class="hover:text-fg">D65</a>
      </p>
    </Reveal>

    <Reveal id="sources" class="site-w mt-20">
      <h2 class="text-title">Sources and terms</h2>
      <ul class="mt-4 space-y-2.5">
        <li v-for="r in RULES" :key="r" class="grid grid-cols-[1rem_1fr] gap-x-3 text-ui text-fg-secondary">
          <span class="mt-2 size-1.5 rounded-full bg-fg-faint" aria-hidden="true" />{{ r }}
        </li>
      </ul>
      <p class="mt-4 text-ui text-fg-secondary">
        The public page is built from an allowlist: a new source stays off it until its terms are read. Sources whose
        terms forbid automated collection (Devpost, Eventbrite, Meetup) are not in this repository; Kaggle, MLH, Zindi
        and HackQuest feed only my private ranking.
        The terms of each source are summarised in
        <a :href="`${REPO}/blob/main/docs/TERMOS.md`" class="text-accent">TERMOS.md</a>.
      </p>
    </Reveal>

    <Reveal id="fields" class="site-w mt-20">
      <h2 class="text-title">Every field</h2>
      <p class="mt-2 text-ui text-fg-muted">What each number on the <a :href="href('ranking')" class="text-accent">ranking</a> means.</p>
      <dl class="mt-6 space-y-6">
        <div v-for="f in FIELDS" :id="`field-${f.id}`" :key="f.id">
          <dt class="flex items-center gap-2 text-ui font-semibold text-fg">
            {{ f.label }}
            <span class="rounded-xl bg-surface px-2 py-0.5 text-meta font-normal text-fg-muted">{{
              f.measured ? 'learned from data' : 'rule'
            }}</span>
          </dt>
          <dd class="mt-1 text-ui text-fg-secondary">{{ f.short }} {{ f.long }}</dd>
        </div>
      </dl>
    </Reveal>
  </SiteLayout>
</template>
