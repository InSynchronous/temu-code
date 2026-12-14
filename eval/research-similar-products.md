# How persona and voice clones work

Research memo for the ahsan clone, 2026-12-11.

I read product documentation, papers, and engineering writeups. I did not run new experiments, but I did count burst lengths and reply rates in the raw Discord pulls; those counts are marked as corpus observations. Numbers below are as reported by the source, with sample sizes where the source gives them. I label vendor claims as claims, and I separate peer-reviewed measurements from preprints and press coverage. The section on where the project already is maps this onto the current prompt-only baseline in `eval/`.

The short version: the systems that feel like a person separate four things that this project currently blends together. They keep a small permanent persona sheet, a separate store of facts and episodes, a relationship state per person, and a policy for when to speak and how many messages to send. Most products ship the first and call the rest "memory." The measured results point to persona context and retrieval quality before model size; pacing is the least measured and the most visible.

## Executive summary

1. **A persona sheet is a schema, not a paragraph.** CharacterGLM splits attributes (identity, interests, views, experience, achievements, relationships, skills) from behaviors (catchphrases, tone, emotional expression, interaction patterns). SillyTavern splits permanent card fields from keyword-triggered lore, and Character.AI splits the character definition from Lorebook entries. The shared rule is: always-relevant voice and identity stay in the prompt; sometimes-relevant facts are retrieved; examples are the first thing dropped when the budget fills.

2. **Memory needs a write policy.** Generative Agents stores observations with timestamps, importance scores, and access times, then retrieves on recency, importance, and relevance. MemoryBank adds a forgetting curve and reinforcement on recall. Mem0 and Zep add extraction, deduplication, and temporal validity. The useful part for this project is not a graph database. It is deciding what gets written, what gets superseded, and what gets forgotten.

3. **Retrieval is mostly a profile-quality problem.** LaMP found that even a random item from the user profile improves personalized output, that a tuned profile beats every retriever variant, and that no retriever wins across tasks. PersonaChat found that persona gains shrink sharply when the persona is paraphrased and lexical overlap is removed. For this project, that means the fact ledger and lane-specific examples matter more than the embedding model. The embedding model is still worth replacing, because Jaccard on six-word messages is close to noise.

4. **Pacing and silence are separate skills.** Stephanie2 decides at every step whether to send or wait, and models delay as thinking time plus typing time. X-TURING shows that human-likeness falls from 51.9% at three turns to 38.9% at ten and 13.3% at 110. PITCH shows that models asked to time a contribution live choose too early, with best-turn accuracy falling from 57.8% offline to 19.0% live; humans manage 23.7%. At the time of this memo the project had no "do not reply" action and no burst timing. Practice now returns no-reply for closers and `[end]` and has a Tamim no-reply branch, and the harness has send delays, bursts, and hyper follow-ups; a general silence policy and timed practice bursts are still missing. That is a larger gap than another style adjective.

5. **The blind A/B is the right instrument, but 37 items is a diagnostic.** At 37 items, 24 correct (64.9%) is needed for p < 0.05. At 100 items the bar is 59.0%, at 150 it is 57.3%, and at 200 it is 56.5%. The current run cannot distinguish a real 55% clone from a coin flip, and one grader cannot separate voice from move selection.

The three changes with the best return are a fact ledger with provenance, a per-friend relationship state that is updated after each session, and a reply policy that can choose silence, a reaction, a short acknowledgment, or a substantive reply. Retrieval and pacing come next. Fine-tuning stays last.

## Comparison table: products and open-source stacks

| System | What it is | Defining mechanism | Evidence quality | What to copy, and what not to |
|---|---|---|---|---|
| Character.AI | Consumer character chat at large scale | Character definition holds voice and core identity; Facts captures persona and side-character details; Story Memory and pins protect canon; Lorebook entries activate on keywords; older context is compressed while pinned items survive | Vendor documentation, no published metrics ([memory](https://blog.character.ai/memory/), [Lorebook](https://blog.character.ai/lorebook/), [support](https://support.character.ai/hc/en-us/articles/52739596326811-Lorebooks)) | Copy the split between permanent definition, protected canon, auto-captured facts, and keyword lore. Do not copy the assumption that more memory equals better memory; the product itself warns that character definitions take context on every turn. |
| SillyTavern | Open-source frontend built on character cards | Card V2 separates `description`, `personality`, `scenario`, `first_mes`, `mes_example`, `system_prompt`, `post_history_instructions`, and `character_book`; example dialogue is pruned as chat grows; lorebook entries have keys, scan depth, token budget, insertion order, and recursion | Open spec and docs, no efficacy study ([spec](https://github.com/malfoyslastname/character-card-spec-v2/blob/main/spec_v2.md), [docs](https://docs.sillytavern.app/)) | Copy the schema and the token-budget discipline. Put voice in permanent fields, examples in a prunable block, and situational facts in triggered entries. Do not copy the roleplay furniture (asterisks, stage directions, narrator voice). |
| Replika | Companion app with a relationship frame | Relationship status sets the register; levels track how much the companion has learned about you; memory is layered, with visible memories and a deeper pattern layer; upvoting a correct memory reinforces it | Vendor help pages, no published metrics ([memory](https://help.replika.com/hc/en-us/articles/37208679176077-How-does-Replika-s-memory-work), [levels](https://help.replika.com/hc/en-us/articles/37208462290829-How-do-Replika-levels-work)) | Copy explicit relationship state and a feedback signal. Do not copy the level gamification or the claim that more chat automatically produces a better model of the person. |
| Pi | Style-first personal companion | Short, curious, supportive turns; the product's identity is the conversational manner, not a fictional backstory. In 2023 Pi remembered about 100 turns of conversation; the 2026 product claims 88+ emotional states and improved memory | Product claims and press, no independent evaluation ([Fortune, 2023](https://fortune.com/2023/05/03/inflection-ai-deepmind-cofounder-mustafa-suleyman-pi-chatbot/), [2026 update](https://inflection.ai/blog/inflection-ai-is-shaping-the-future-of-personal-intelligence)) | Copy the discipline of a consistent manner and short turns. Do not treat "emotional intelligence" claims as measured. The project's target is a specific person, not a supportive coach, so most of Pi's warmth is wrong for this voice. |
| Meta AI personas / AI Studio | Celebrity character bots, then creator-made bots | 28 characters with backstories, celebrity "embodiments," and social profiles; the bots were shut down after less than a year, and Meta pivoted to AI Studio so creators could make bots of themselves | Press and product announcements, no metrics; low engagement reported ([launch](https://about.fb.com/news/2023/09/introducing-ai-powered-assistants-characters-and-creative-tools/), [shutdown](https://www.theverge.com/2024/7/30/24209918/meta-celebrity-lookalike-ai-chatbots-moves-on)) | Copy the idea of a character bible and a platform-native profile. Do not copy the celebrity-casting approach; it produced novelty bots, not relationships, and the shutdown is the strongest evidence in this table that a persona without memory does not retain users. |
| Grok companions | Anime companion avatars inside Grok | Affection levels, visual presence, and a relationship frame; memory is reported as spotty across sessions in hands-on reviews | Press and hands-on coverage, no metrics ([launch](https://techcrunch.com/2025/07/14/elon-musks-grok-is-making-ai-companions-including-a-goth-anime-girl/), [review](https://www.wired.com/story/elon-musk-xai-ai-companion-ani/)) | Copy the lesson that relationship progression is a separate state variable. Do not copy the substitution of affection levels for actual recall. |
| Delphi | Digital twin of a person's writing and voice | Ingests documents, links, podcasts, YouTube, and audio; generates a Purpose and Speaking Style profile from the content; Groups adapt tone by audience; strict mode answers only from trained content, adaptive mode infers; corrections are fed back | Vendor documentation and an engineering customer story, no independent evaluation ([style guide](https://www.delphi.co/blog/the-delphi-style-guide-make-your-digital-mind-unmistakeably-you), [response settings](https://help.delphi.co/articles/16044198-response-settings), [ingestion](https://www.assemblyai.com/customers/delphi-customer-story)) | Copy per-register style profiles, a strict grounding mode, and a correction loop. Do not copy the temporal belief graph at this scale; the project has four blog posts and 2,568 chat messages. |
| Personal.ai | Personal language model over a memory stack | Memory blocks carry time, date, source, scope, and text; retrieval matches 8-10 blocks per prompt; a "Personal Score" balances stored memory against the live context; the vendor claims unlimited memory outside token limits | Vendor documentation, no independent evaluation ([PLM](https://www.personal.ai/plm-personal-and-large-language-models), [memory stack](https://docs.personal.ai/documentation/training/memory-stack)) | Copy the metadata on each memory block and the idea of a retrieval budget. Treat "unlimited memory" as marketing; the same docs say only 8-10 blocks are used per response. |
| Second Me | Open-source "AI self" trained on a person's data | Three layers: L0 raw data, L1 natural-language summaries, L2 a LoRA/DPO-trained Qwen2.5-7B; local hosting; synthetic memory QA and context-critique tasks | Paper with automated evaluation on one internal user, 132 notes and 62 todos, 60 queries per task; no public benchmark result is reported ([paper](https://arxiv.org/abs/2503.08102), [repo](https://github.com/mindverse/Second-Me)) | Copy the layered design and local-first stance. Do not copy the "37% over GraphRAG" claim; it is not in the paper, and the published evaluation is a synthetic task set for one user. |

The product table has a pattern. Every system that survives contact with users separates stable identity from changing facts, and every system that markets "memory" without a benchmark has weak or missing evidence. Character.AI and SillyTavern are the most useful because their schemas are public. Delphi and Personal.ai are useful because they describe the ingestion and scoping work that this project has not done. Replika, Pi, Meta, and Grok are useful mainly as counterexamples: relationship theater without recall does not hold.

## Comparison table: persona and memory methods

| Work | Mechanism that matters | Measured result | What to copy |
|---|---|---|---|
| Generative Agents ([Park et al., 2023](https://arxiv.org/abs/2304.03442)) | Memory stream of observations with timestamps, importance 1-10, and last-access time; retrieval score is a weighted sum of recency (exponential decay, 0.995), importance, and cosine relevance; reflections are generated when accumulated importance crosses 150 and are stored as memories | Human believability (TrueSkill): full architecture 29.89, no reflection 26.88, no reflection or planning 25.64, crowdworker 22.95, no memory/planning/reflection 21.21 | Copy the three-part retrieval score, the access timestamp, and periodic reflection. Do not copy the whole simulation loop; the project needs a memory store, not a town of agents. |
| MemoryBank ([Zhong et al., 2023](https://arxiv.org/abs/2305.10250)) | Ebbinghaus-style decay, `R = e^(-t/S)`; recall increments memory strength and resets elapsed time, so repeated memories persist longer | 194 probing questions over 10 days of simulated conversation; retrieval accuracy 0.711-0.856, response correctness 0.418-0.716 depending on model and language | Copy decay plus reinforcement. A fact mentioned once should fade; a fact the friend repeats should get stronger. Do not copy the specific constants without testing on this corpus. |
| MemGPT ([Packer et al., 2023](https://arxiv.org/abs/2310.08560)) | OS-style main context and external context; working context for key facts; FIFO queue with recursive summary; the model calls functions to page memory in and out | Deep Memory Retrieval: GPT-4 32.1% baseline to 92.5% with MemGPT; GPT-4 Turbo 35.3% to 93.4% | Copy the working-context idea: a small, editable block of current facts and open loops. Do not build the full paging system for 2.8k messages; a later Zep evaluation found full-context at 94.4%, slightly above MemGPT's 93.4%. |
| Zep ([Rasmussen et al., 2025](https://arxiv.org/abs/2501.13956)) | Temporal knowledge graph; entities and facts are edges with validity intervals; retrieval returns relevant edges and entity summaries | LongMemEval-S: 71.2% vs 60.2% full-context with GPT-4o, and 63.8% vs 55.4% with GPT-4o-mini, using about 1.6k context tokens instead of 115k; DMR is saturated | Copy validity intervals and entity resolution if facts change often. Do not start with a graph database. The measured gain is on long histories, and this corpus is small. |
| Mem0 ([Chhikara et al., 2025](https://arxiv.org/abs/2504.19413)) | Extract salient facts from conversation, consolidate and deduplicate them, retrieve a compact set | LOCOMO: 26% relative improvement in LLM-as-judge over OpenAI's memory, 91% lower p95 latency and over 90% token savings; graph variant adds about 2% overall; adversarial questions were excluded | Copy extraction, consolidation, and a small retrieval budget. Do not copy the graph layer; the paper's own results show it is not the source of the gain. |
| RMM (ACL 2025, [paper](https://aclanthology.org/2025.acl-long.413/)) | Prospective reflection summarizes at utterance, turn, and session granularity; retrospective reflection reranks retrieved memories using citations | LongMemEval: 70.4% accuracy and 69.8% recall@5 with GTE, vs 63.6% and 62.4% for plain RAG; MSC METEOR 33.4 vs 27.5 | Copy session-level summaries and a reranker. Do not copy the online RL loop; it needs more data than this project has. |
| LongMemEval ([Wu et al., 2025](https://arxiv.org/abs/2410.10813)) | 500 questions over five abilities: information extraction, multi-session reasoning, knowledge updates, temporal reasoning, and abstention | Commercial assistants scored 0.33-0.71 vs 0.92 for offline reading with GPT-4o; long-context models dropped 30-60% when reading the full history | Copy the five abilities as a test plan, especially abstention and knowledge updates. Do not assume a chat transcript plus a vector index is memory. |
| ChatHaruhi ([Li et al., 2023](https://arxiv.org/abs/2308.09597)) | Retrieves scene-level script excerpts by sentence embedding, keeps a separate 1,200-token chat history, and builds a prompt from system prompt, retrieved scenes, history, and query | 32 characters, 54k dialogues; automatic evaluation uses embedding similarity on 30 held-out stories per character; the v1 paper says the human study and quantitative results are still in progress | Copy scene-level retrieval and the explicit token budget. Do not rely on the paper as evidence that the method beats baselines; its own evaluation was unfinished at publication. |
| RoleLLM ([Wang et al., 2024](https://arxiv.org/abs/2310.00746)) | Role profile with description and catchphrases, denoised structured dialogues, context-based instruction generation, and role-conditioned fine-tuning | 100 roles, 168,093 samples; RoleLLaMA-7B human win rate 52.0% vs GPT-4 RoleGPT on instruction generalization and 56.1% on role generalization; Character.AI 30.2%; three graduate-student annotators on a 500-instruction subset | Copy the profile fields and the denoising step. Raw script data underperformed base LLaMA, which is a warning that more exemplars is not automatically better. |
| CharacterGLM ([Zhou et al., 2024](https://arxiv.org/abs/2311.16832)) | Attributes (identities, interests, viewpoints, experiences, achievements, social relationships, skills) plus behaviors (linguistic features, emotional expression, interaction patterns); character prompt is concatenated with dialogue for fine-tuning | 10 annotators each created two characters and interacted for at least 20 turns; CharacterGLM-66B overall 4.21 vs GPT-4 4.15 and engagement 4.23 vs 3.97 on a 1-5 scale; the 6B model scored 3.08 overall | Copy the attributes/behaviors split and the evaluation dimensions: consistency, human-likeness, engagement. Treat the 66B win as a vendor-adjacent result; it is a small human panel, not a public benchmark. |
| PersonaChat ([Zhang et al., 2018](https://arxiv.org/abs/1801.07243)) | Condition the next utterance on a profile of five persona sentences, with a profile memory network that attends over them | 1,155 personas, 10,907 dialogues; hits@1 0.509 with the original persona vs 0.318 without, but only 0.354 with a paraphrased persona | Copy the profile-conditioning result and the warning: lexical overlap inflates the gain. A fact ledger should store paraphrases and the underlying fact, not just the sentence Ahsan once typed. |
| LaMP ([Salemi et al., 2024](https://arxiv.org/abs/2304.11406)) | Retrieve items from a user profile and put them in the prompt; compare BM25, Contriever, recency, random, and tuned profile representations across seven tasks | 23.5% relative average gain with fine-tuning and 12.2% zero-shot; in most cases a random profile item already beats no profile; the best retriever varies by task; more retrieved items generally helps | Copy the profile-first framing and the time-based split. Do not over-invest in retriever choice before the profile is good. |
| PersonaMem ([Jiang et al., 2025](https://arxiv.org/abs/2504.14225)) | Dynamic user profiles across up to 60 sessions and 1M tokens; tests recall, preference updates, reasons for updates, and generalization | 20 personas, 180+ histories, about 6k query-response pairs; frontier models around 50% overall | Copy the preference-update tests. A static persona sheet will fail the moment a friend changes a plan or an opinion. |
| STRAP ([Krishna et al., 2020](https://arxiv.org/abs/2010.05700)) | Reformulates style transfer as paraphrase generation with retrieved style exemplars; evaluates style accuracy, semantic similarity, and fluency jointly at the sentence level | On GYAFC formality, a naïve copy-or-retrieve baseline can beat prior systems under corpus-level geometric-mean scoring; STRAP's joint metric exposes it | Copy the joint style-plus-content evaluation and the warning that aggregate style stats can be gamed by copying or retrieving. Do not copy the paraphrase model; the project is not doing unsupervised style transfer. |

Two things stand out. First, the memory papers measure fact recall on synthetic or curated benchmarks, not voice. A system can score well on LongMemEval and still write nothing like the person. Second, the persona papers measure role consistency and human preference, not whether the clone knows what the person actually thinks. This project needs both, and the two evaluations should stay separate.

## Comparison table: pacing, silence, and evaluation

| Work | Mechanism that matters | Measured result | What to copy |
|---|---|---|---|
| Turing test ([Jones & Bergen, 2024](https://arxiv.org/abs/2405.08007)) | Preregistered two-player Turing test; five-minute conversations; 100 games per condition; ELIZA as a manipulation check | GPT-4 judged human 54% of the time, GPT-3.5 50%, humans 67%, ELIZA 22%; in a replication with undergraduates, GPT-4o reached 76% vs humans 71%; 43% of verdict reasons were linguistic style and 24% socio-emotional | Copy the blind, randomized, per-item design and the manipulation check. Do not treat a 50% pass rate as proof of a good clone; the human baseline is only 67%. |
| X-TURING ([Wu et al., 2025](https://aclanthology.org/2025.acl-long.293/)) | Burst dialogue: several messages in a row before the other side replies; long pseudo-history plus a short live conversation; X-turn pass rate | 236 human judges, 25 topics; GPT-4 pass rate 51.9% at 3 turns, 38.9% at 10, 13.3% at 110 | Copy burst turns and the long-horizon test. A single-message A/B overstates how human the clone is. |
| Stephanie2 ([Yang et al., 2026](https://aclanthology.org/2026.emnlp-main.501/)) | At each step, choose `wait` or `response`; if responding, generate one short message; delay = thinking characters × 0.02s + response characters × 0.2s, minus system latency; cap the turn in a time window | 12 volunteers, 247 valid questionnaires; role-identification pass rate 49.6-56.2% vs 36.1-50.6% for the previous system; words per message 7.29 vs human 5.84; average consecutive messages 1.66 vs human 1.70; pacing preferred 71.75% in a timing-only comparison | Copy the explicit send/wait action, the separate thinking and typing delay, and the burst-length distribution. Do not copy the exact coefficients without calibrating to Discord. |
| Response-time studies ([Gnewuch et al., 2018](https://aisel.aisnet.org/ecis2018_rp/113); [Gnewuch et al., 2022](https://link.springer.com/article/10.1007/s12599-022-00755-x)) | Dynamic delay scaled to message complexity; delay as a social cue | 2018: 79 participants, dynamic delays raised perceived humanness 5.53 vs 4.46, social presence 3.70 vs 2.95, satisfaction 5.17 vs 4.61 on 7- and 9-point scales. 2022: 202 participants, delay helped novices but hurt experienced users | Copy the finding that instant replies feel machine-like and that delay should scale with complexity. Do not assume a delay helps everyone; the 2022 study shows the effect reverses with experience. |
| Koala ([Kang et al., 2025](https://dl.acm.org/doi/full/10.1145/3708359.3712089)) | The LLM generates a candidate response and scores its value; the agent speaks only above a threshold; hard override to reply when its name is mentioned, and to stay silent when another participant is named | User study in group chat, no single accuracy number; the paper reports that the LLM was unreliable at addressee detection, which is why the hard rules were added | Copy the value threshold and the name-mention override. Do not rely on the LLM alone to know whether a message is for it. |
| PITCH ([2026](https://arxiv.org/abs/2610.25896)) | Given a fixed candidate contribution, choose the ideal turn, an acceptable window, or do-not-surface; compares offline placement with live decision-making | 384 contributions, 1,091 judgments, 89 participants, 35 conversations; best-turn accuracy 57.8% offline vs 19.0% live; humans 23.7%; premature placements 46.4% vs 39.7%; 93% of model justifications cite relevance and almost none consider waiting | Copy the three-way decision (now, later, never) and the live evaluation. Do not evaluate timing only on a static transcript. |
| Read the Room ([2026](https://doi.org/10.1145/3772363.3798392)) | Studies when an agent should join mixed casual and task-oriented group chat | 6 dyads; proactive participation was welcome when the conversation stalled or the task was settled, and disruptive during active opinion exchange, especially casual talk | Copy the rule: do not interject during active exchange; wait for a stall, a direct question, or a settled task. |
| Burrows's Delta ([Burrows, 2002](https://doi.org/10.1093/llc/17.3.267); [Evert et al., 2015](https://aclanthology.org/W15-0709.pdf)) | Z-scores of the most frequent words, then a distance metric; cosine Delta normalizes the feature vector and is the most stable variant | Works well on texts over 1,500 words, and can narrow candidates at 100 words; 25 authors × 3 novels in the Evert evaluation; cosine Delta clustered most texts correctly | Copy the function-word style vector and the distributional comparison. Do not apply it per six-word message; the method is built for longer texts. |
| Writeprints ([Abbasi & Chen, 2008](https://dl.acm.org/doi/10.1145/1344411.1344413)) | Lexical, syntactic, structural, content-specific, and idiosyncratic features; author-level feature selection | Up to 94% accuracy across 100 authors on online datasets; later work shows adversarial imitation and obfuscation push stylometry toward chance | Copy the feature families for the style report: characters, punctuation, function words, word lengths, misspellings. Do not treat attribution accuracy as a measure of voice quality. |
| PAN 2024 authorship verification ([Ayele et al., 2024](https://downloads.webis.de/pan/publications/papers/ayele_2024.pdf)) | Large paired human/machine verification task with 65 obfuscation variants | 1,087 human + 1,087 AI bootstrap texts, 3,984 main test cases; best system mean score 0.924; short 35-word texts were hard for every system | Copy the scale and the obfuscation tests. Do not train a discriminator on 37 items; it will learn the split. |
| AI-text detector fragility ([Sadasivan et al., 2023](https://arxiv.org/abs/2303.11156)) | Stress-tests watermark, neural, zero-shot, and retrieval detectors with recursive paraphrasing | DetectGPT AUROC fell from 96.5% to 59.8% after paraphrasing; watermark TPR at 1% FPR fell below 20% after five paraphrase rounds | Copy the caution: a classifier win is a diagnostic, not proof that the voice is wrong. Do not use detector output as the primary metric. |
| RAG, Self-RAG, ALCE ([Lewis et al., 2020](https://arxiv.org/abs/2005.11401); [Asai et al., 2024](https://arxiv.org/abs/2310.11511); [Gao et al., 2023](https://arxiv.org/abs/2305.14627)) | Retrieve passages, generate with citations, critique whether the evidence supports the claim, and abstain when it does not | Self-RAG citation precision 66.9-70.3 vs 2.9-5.5 for retrieval-augmented baselines; on ALCE's ASQA set, ChatGPT with reranking reached 84.8 citation recall and 81.6 precision, and ALCE's NLI check had Cohen's kappa of 0.70 for recall and 0.53 for precision against humans | Copy claim-level grounding and abstention. Do not let a link dump become a book report; the reply still has to sound like a text message. |
| Lost in the Middle ([Liu et al., 2024](https://aclanthology.org/2024.tacl-1.9/)) | Varies the position of the answer-bearing document in a long context | GPT-3.5 multi-document QA can drop more than 20% when the evidence is in the middle; worst cases fall below closed-book accuracy of 56.1% | Copy the placement rule: put retrieved facts and link claims at the end of the prompt, close to the instruction. Do not assume a long context is used evenly. |

## The defining characteristics

### 1. A persona sheet is a schema with a token budget

CharacterGLM's useful contribution is not its model. It is the separation of attributes from behaviors. Attributes are what the character knows, believes, has done, and cares about. Behaviors are how the character says it: catchphrases, tone, emotional expression, interaction patterns. A single paragraph that mixes "Ahsan is a builder" with "he says bro and yeh" gives the model no way to update one without damaging the other.

SillyTavern makes the same split concrete. Name, description, personality, and scenario are sent every turn. Example dialogue is inserted while there is room, then dropped as history grows. Lorebook entries stay out of the prompt until a keyword fires. Character.AI's support page states the rule plainly: always-relevant identity goes in the definition; sometimes-relevant world detail goes in a Lorebook. Delphi adds a third axis, Groups, so the same person can have a different tone with employees, friends, and customers.

The lesson for this project is that the current style card and lane cards are doing two jobs badly. They contain voice rules and topic lists, but no stable identity, no beliefs, no project facts, and no explicit "what I do not know." The model fills that gap with invention, which is exactly how the Cisco and Optiplex stories appeared. A persona sheet should hold identity, current projects, technical stack, strong opinions, school and team context, money context, important people, and a list of known unknowns. The lane card should hold only the local register: topics, slang rates, emoji rates, and what not to import.

The schema I would use has five blocks:

- **Identity and voice:** who Ahsan is, what he builds, how he argues, what he refuses to do. Stable, short, always in the prompt.
- **Current facts:** projects, parts, grants, classes, teams, prices, dates. Each with a source and a date. Retrieved, not always in the prompt.
- **Opinions:** positions on AI, open source, school, crypto, race, institutions. Each with a strength and a "last confirmed" date.
- **Relationships:** who matters and the stable shape of each relationship. The changing state (open loops, promises, recent topics) lives in the per-friend file described below.
- **Known unknowns:** topics where the corpus has no fact. The model should ask or deflect, not invent.

A workable size is 400-700 words for the global sheet and under 200 words per lane card. Anything longer belongs in the fact ledger or a retrieved memory. The sheet is the part the model sees every turn; it should carry the voice and the stable facts, not the whole biography.

The evidence that this works is indirect but consistent. CharacterGLM's human panel preferred the 66B model with explicit attributes and behaviors over GPT-4 on engagement, 4.23 vs 3.97. RoleLLM's role profiles and catchphrases, combined with role-specific fine-tuning, helped a 7B model reach a 52% human win rate against GPT-4's role prompting. Neither result isolates the schema from the training data, but both point the same way: explicit structure beats a paragraph of adjectives.

### 2. Memory needs a write policy, not just a read policy

The memory papers are often read as retrieval papers. The more useful reading is that they are write-policy papers. Generative Agents assigns importance at creation, records the last access time, and reflects when accumulated importance crosses a threshold. MemoryBank decays memories that are not recalled and strengthens those that are. Mem0 extracts and consolidates before it retrieves. Zep attaches validity intervals so a fact can be true from one date to another. LongMemEval tests knowledge updates and abstention, not just recall.

A clone that remembers everything is as wrong as a clone that remembers nothing. The friend's old joke, the abandoned project, the price that changed, and the plan that was cancelled all need different treatment. The project's current practice chat keeps the last N messages and nothing else, so it cannot do any of this. The prompt baseline has no store at all.

A workable write policy for this corpus:

- Store a fact only if it is about Ahsan, a shared plan, or a person/project that recurs. Do not store the friend's transient opinions as Ahsan's.
- Give every fact an entity, attribute, value, source message ID, date, confidence, and visibility (global or friend-specific).
- Score importance 1-10 at write time. Only 6+ goes into long-term memory; the rest stays in the episode buffer.
- Deduplicate on entity plus attribute. A new value supersedes the old one but keeps the old row with an end date.
- Decay unmentioned facts slowly. A fact recalled in conversation gets its access time reset and its strength incremented.
- Reflect weekly: "what is Ahsan working on, waiting on, arguing about, and planning?" Store the summary as a first-class memory with links back to the evidence.

This is more than a vector index, but it is much less than Zep. At 2.8k messages, a JSONL ledger plus a small embedding index will be cheaper to build and easier to debug than a graph database.

### 3. Retrieval is mostly profile quality and placement

LaMP is the most useful reality check. A random item from the user profile already improves personalized output over no profile. A tuned profile representation beats BM25, Contriever, and recency, and no retriever wins across all seven tasks. More retrieved items generally helps. The lesson is not "retrieval doesn't matter." It is that the profile is the bottleneck, and the retriever is a second-order choice.

PersonaChat adds a warning. With the original persona sentences, hits@1 rises from 0.318 to 0.509. With paraphrased personas that remove lexical overlap, it falls to 0.354. A retriever that only matches words will look better than it is on this corpus, because the same slang and project names recur. The clone needs retrieval that matches situations, not just tokens.

ChatHaruhi's scene-level retrieval is the right granularity. It retrieves a story excerpt with the exchange around the reply, not a single line. That preserves the call-and-response pattern, which is most of what makes a reply sound like a person. The project currently retrieves single reply pairs by Jaccard over the context and reply. That is a reasonable cheap baseline, but it discards the rhythm of the surrounding messages.

The concrete retrieval design I would test:

- Embed each example as `friend + last 4 context messages + reply`, not just the reply. The query is the current context.
- Filter to the same friend. Allow global persona facts and blog paragraphs as separate sources, never mixed into the same example block.
- Start with `0.55 * cosine + 0.25 * BM25 + 0.15 * recency + 0.05 * importance`, normalized. Add a small register match bonus.
- Retrieve 6 examples, then apply MMR with lambda 0.7 to avoid six versions of the same joke. Compare 3 vs 6 in the blind test.
- Put the persona sheet at the top, before the examples. Put examples before the conversation, because they teach style. Put retrieved facts and link claims after the conversation and immediately before the instruction, because the model attends to the end of the context more reliably. Lost in the Middle shows a U-shaped curve, with the middle losing.
- Cap retrieved context at 600-1,200 tokens. ChatHaruhi capped script retrieval at 1,500 tokens and chat history at 1,200; for a 6-10 word reply, the lower end is likely enough. Test the cap rather than guessing.

The project's current Jaccard retrieval is not worthless. It is a control. Keep it as a condition after the embedding version lands, so the comparison says whether the embedding model earned its complexity.

### 4. Exemplars carry register better than adjectives

The style card says "dry, blunt, lowercase, short." The model can follow that and still sound like a generic Discord user. What fixes the voice is a set of real replies from the same friend, in the same kind of turn. ChatHaruhi, RoleLLM, and SillyTavern all converge on example dialogue as a primary style signal. The project's own run supports this: `fewshot` averages 9.6 words against the real 9.5, and the lane cards fixed the obvious topic leaks. The remaining failures are distributional, not descriptive. The first global run put `bro` in 57% of replies to MyNameIsEgg against 14% in the real test rows; the per-person run brought that to 14%, and the five-friend run still reached 40% in some lanes against 0% in the test rows. Every `fewshot` reply starts lowercase, against 60% of real messages. The lane card fixed the topics; it did not fix the rates.

That points to a different example design. Six examples per friend is enough if they cover the space. Right now they likely cluster around one register and one length. The next set should be stratified by:

- **Turn type:** reaction, answer, question, correction, continuation, closing.
- **Length:** 2-5 words, 6-12, 13-40.
- **Burst:** single message, two-message burst, three-message burst.
- **Casing:** capitalized start vs lowercase start.
- **Media/link:** a reply to a link, a reply to a meme, a reply to a one-word message.
- **Emoji:** with and without.

The goal is not 100 examples per friend. It is six examples that make the distribution visible. The model is better at copying a pattern it can see than at inferring a rate from "about 3% emoji."

The lane cards also need an explicit negative example or two. "Do not import lab pricing" is weaker than one real reply that shows the lane boundary. RoleLLM's denoising result is relevant here: raw script data performed worse than base LLaMA, because the raw data contained noise and out-of-character lines. A few clean, representative examples beat a larger pile.

### 5. Pacing is an action policy plus a timing model

Stephanie2 is the clearest description of what this project is missing. At every step the model chooses `wait` or `response`. If it responds, it sends one short message. The display delay is a function of thinking characters and response characters, minus system latency. The result is a system that can listen while the other person is still typing, then send two or three short messages in a row, then stop. On a role-identification test it reached 49.6-56.2% pass rates, and its words per message (7.29) and average consecutive messages (1.66) were close to the human reference (5.84 and 1.70). A timing-only comparison preferred its pacing 71.75% of the time.

X-TURING shows why this matters for evaluation. When the test allows burst dialogue and runs longer, GPT-4's pass rate drops from 51.9% at three turns to 38.9% at ten and 13.3% at 110. A clone that looks good in a one-message A/B can fall apart in a ten-message conversation because it cannot sustain the rhythm.

The project already has the data to model this. In a rough count of the raw pulls, one-message runs are 41-62% of Ahsan's runs, two-message runs are 23-27%, and runs of three or more are 11-34%. A run here means consecutive messages from Ahsan with gaps under 120 seconds, reset by any message from the friend. Multi-message turns are common enough that a one-message-only policy is wrong. The current prompt says "most of the time one message, up to 3," which is directionally right but leaves the model to guess the distribution. It also has no timing at all: the practice server returns the full string at once.

The change is to separate generation from delivery:

1. The model outputs a small plan: `action` (`silence`, `reaction`, `reply`), `messages` (1-3 strings), and an optional `think` string.
2. A scheduler sends each message with a delay based on `k_think * think_chars + k_type * message_chars`, plus jitter, minus the model latency. Start with `k_think = 0.02`, `k_type = 0.2`, then calibrate to the per-friend median reply time.
3. The burst length is sampled from the friend's empirical distribution, not fixed at 3. If the sampled length is 2, the model must produce exactly 2 messages or choose 1 deliberately.
4. The UI shows a typing indicator between messages. On Discord, this is a real API call; in the practice app, it is a delay and a placeholder.
5. The evaluation reports the burst-length distribution and the delay distribution, not just words per message.

The 2022 response-time study adds a caveat: delayed responses helped novice users but hurt experienced ones. The friends know Ahsan. A three-second delay before every reply will feel wrong. The delay should be short for short replies and longer only when the model is "thinking" about something technical. The target is the observed median, not a chatbot demo.

### 6. Silence is a decision, and relevance is the wrong trigger

PITCH is the most directly useful paper for the shared-reel problem. It fixes the candidate contribution and asks only when, if ever, it should appear. Models given the full conversation place contributions reasonably well (57.8% best-turn accuracy). Models deciding live, as the conversation unfolds, drop to 19.0%, worse than the human 23.7%, and nearly half of their placements are premature. The reason is in the reasoning traces: 93% of justifications cite relevance, and almost none consider waiting.

A shared reel is usually not a question. It is a bid for acknowledgment, a joke, or a "look at this." The right response is often a reaction or a two-word reply, not a substantive comment. The wrong response is a paragraph explaining the video. The project's raw data supports the low-cost-acknowledgment prior: friends' empty-content messages are followed by one of Ahsan's messages within an hour 67-100% of the time, with a median latency of 15-85 seconds. In the 95 reply pairs whose last context message is `[media]`, the mean reply is 6.2 words. Those counts are small (6-36 per friend) and the empty content may include stickers or custom emoji, so treat this as a rough prior, not a law. It still argues against a silence-first policy. The group-chat papers are proxies for the timing decision, not direct evidence about a two-person thread.

The useful action set is:

- **Silence:** no message, no reaction. In a DM, use it when the friend is still sending a burst or when the message is a link/media drop with no ask. In a group, use it when the message is not for Ahsan or the conversation is between other people.
- **Reaction:** an emoji or a one-word acknowledgment. Use for media, jokes, and "look at this" messages.
- **Reply:** a substantive message. Use for direct questions, technical asks, plans, and emotional bids.
- **Burst:** two or three messages. Use when the reply has a reaction plus a point, or a correction plus a reason.

The policy can start as a small classifier on features that are already in the corpus: direct question mark, name mention, reply-to-Ahsan, media-only, link-only, last sender, time since last message, number of messages in the last ten minutes, whether the friend is still typing or sending, and the friend's own base rate. Label decision points from raw conversations: for each friend message during an active session, did Ahsan's next message arrive within 30 minutes and before the friend's next message? Exclude sleep hours and gaps over two hours. Then train a logistic regression or gradient-boosted tree, with a per-friend intercept. A rule layer handles the obvious cases: name mention or direct question goes to reply; media-only goes to reaction or acknowledgment; in a group, active friend-to-friend exchange goes to silence.

The LLM can make the final call with the policy and a few examples, but it should not be the only gate. Koala found that its LLM was unreliable at identifying the intended addressee, which is why the developers added hard rules for name mentions. The same failure will show up here.

### 7. Link reading is a grounding problem

The current `link_reader.py` is a scraper, not an ingestion pipeline. It fetches up to 1,400 characters of article text, reads X oEmbed and YouTube oEmbed, and explicitly cannot extract PDF text, watch a video, or see an image. It then passes the raw text into the prompt. That is enough to know a link's title. It is not enough to reply about the link without inventing.

The RAG literature is clear about the fix. Retrieve passages, generate with citations, critique whether the cited evidence supports the claim, and abstain when it does not. Self-RAG's citation precision is 66.9-70.3, against 2.9-5.5 for retrieval-augmented baselines. On ALCE's ASQA set, ChatGPT with reranking reached 84.8 citation recall and 81.6 precision; ALCE's NLI check had Cohen's kappa of 0.70 for recall and 0.53 for precision against humans. The exact numbers matter less than the structure: claim, evidence, confidence.

A link pipeline for this project:

1. **Fetch and extract.** Use a readability extractor for articles, `pdftotext` or `pypdf` for PDFs, `yt-dlp` for YouTube captions, the GitHub API for READMEs, and the existing oEmbed for X. Cache by URL with a fetched-at date.
2. **Extract claims.** Ask for 3-5 claims, each with a direct quote from the source and a confidence. Reject claims without a quote. This is the step that prevents the model from summarizing a page it did not read.
3. **Pass claims, not pages.** Format a small block with `[1] title, site, fetched date`, then claim and quote. Put it after the conversation and before the instruction.
4. **Constrain the reply.** "Use at most one claim. If the claim is not in the block, do not assert it. If the link could not be read, say so in Ahsan's voice and ask what it was." A two-word "can't open it" is better than a fabricated summary.
5. **Promote only discussed facts.** A link should not enter long-term memory just because it was sent. If Ahsan replies about it, or the friend asks a follow-up, extract the fact into the ledger with the URL and date. Otherwise keep it in the conversation buffer.

The last point is the write policy again. Character.AI's Story Memory and Personal.ai's memory blocks both give the user explicit control over what sticks. For a clone, the decision should be automatic but conservative: conversation links are ephemeral; discussed links become facts.

### 8. Evaluation has to separate voice, move, memory, and pacing

The Turing test result is often quoted as "GPT-4 passes." The more useful details are the human baseline (67%), the manipulation check (ELIZA at 22%), and the reasons: 43% linguistic style, 24% socio-emotional, 10% knowledge and reasoning. People are judging tone and plausibility, not factual accuracy. That is why the project's blind A/B is the right primary instrument, and why a style-only test is necessary. A conversation test mixes voice with move selection; a style-only test isolates voice.

X-TURING adds the long-horizon dimension. CharacterEval adds the dimensions that matter for a persona: conversational ability, character consistency (knowledge exposure, accuracy, hallucination, persona behavior, persona utterance), role-playing attractiveness, and personality back-testing. CharacterGLM adds out-of-character rate, contradiction, repetition, and proactiveness. The project does not need all thirteen metrics, but it does need separate scores for "sounds like Ahsan" and "says the right thing."

The evaluation plan I would build:

| Suite | Items | What it measures | Metric | Notes |
|---|---:|---|---|---|
| Style-only chat | 60 real + 60 generated | Voice with no conversation context | Blind accuracy, 95% CI | 50% is the target; this isolates style from move selection. |
| Style-only blog | 40 real + 40 generated | Long-form voice | Blind accuracy, style stats | Keep the two modes separate. |
| Reply selection | 80 decision points, 40 reply and 40 no-reply | Whether to speak at all | Accuracy, precision/recall for silence, calibration | Label from active sessions, not sleep gaps. |
| Memory probes | 50 questions | Fact recall, updates, temporal order, abstention | Exact/partial/abstain | Include 10 unanswerable questions. |
| Link probes | 20 URLs, 2 questions each | Grounding and citation | Claim recall, unsupported assertions | Human spot-check every claim. |
| Long-horizon chat | 10 conversations × 20 turns | Drift, callbacks, pacing | Pass rate every 5 turns, callback accuracy | Simulate the friend with a separate model, then human-check. |

At 37 items, the current test needs 24 correct (64.9%) for p < 0.05. At 100 it needs 59.0%, at 150 57.3%, at 200 56.5%. The first move is not 1,000 items. It is 100 chat items, 60 blog items, two graders on a 50-item overlap, and a preregistered primary metric. Report the per-friend split, not just the pooled number. A clone that is good with Tomatofu and bad with MyNameIsEgg is not done.

The classifier discriminator should wait until there are at least 300 generated samples and 300 real samples, split by conversation or day, never by random message. PAN 2024 used 1,087 human and 1,087 AI texts for development and 3,984 test cases, and short 35-word texts still challenged every system. This corpus is mostly six-word messages. A classifier trained on 37 items will learn the split, not the voice. When it is ready, report AUC with a confidence interval and treat it as a diagnostic. Sadasivan's paraphrase result (DetectGPT AUROC 96.5% to 59.8%) is the reason not to treat a detector win as a verdict.

## Where the project already is

| Capability | Current state | What the research says | Verdict |
|---|---|---|---|
| Global style card | `eval/style/chat.md` and `eval/style/blog.md` | Useful, but it mixes voice with delivery rules and has no identity or facts | Keep, split into voice rules and persona sheet |
| Per-friend lane cards | Five cards in `eval/style/people/` | The lane split is real; the vocabulary evidence in `personality-analysis.md` supports it | Keep, tune rates from data |
| Per-friend examples | Six per friend in `fewshot` | Enough if stratified; current set likely clusters | Keep, stratify by turn type, length, burst, casing |
| Cheap retrieval | Jaccard over context and reply, 3 examples | Jaccard is a control, not a real retriever; single-line examples lose rhythm | Replace with embeddings plus BM25 and scene-level examples; keep Jaccard as a control |
| Link reading | 1,400 characters, no PDF, no YouTube transcript, no image | Grounding needs claims and quotes; raw page text invites invention | Upgrade before trusting any link reply |
| Blind A/B | 37 items, one grader, five chat conditions and three blog conditions | Right design, underpowered; one grader cannot separate voice from move | Expand to 100 chat and 60 blog items, two graders, CI |
| Practice chat | Last N messages, lane card, six examples, links | No memory, no relationship state, no silence, no pacing | Use it as the integration surface for the new state and policy |
| Style stats | Mean words, punctuation, casing, emoji; per-person report | Distributions matter; means hide the failures | Add JS divergence, burst-length distribution, delay distribution |
| Held-out split | By date and conversation, 25 chat + 12 blog | Correct; keep it | Keep, add a style-only split |
| Persona facts | Missing | The main cause of invented stories | Build first |
| Relationship state | Missing | The difference between "knows facts" and "knows the relationship" | Build second |
| Memory store and reflection | Missing | Needed for callbacks and continuity | Build a light version |
| Multi-message pacing | Prompt says up to 3 lines; no timing | Stephanie2 and X-TURING show this is a separate skill | Build action plus scheduler |
| Passive reply policy | Missing; the system always replies | PITCH and Koala show relevance is not enough | Build a four-way action: silence, reaction, reply, burst |
| Classifier | Deferred | Right call at 37 items; wrong call at 300+ | Build after 300 samples |
| Local-first | Hosted DeepSeek call in the baseline | The current path breaks the project's own rule | Swap transport after the voice work, not before |

## Prioritized changes

The ranking is by expected effect per unit of effort, not by ambition. Effort is S (a day or two), M (a week), or L (multiple weeks). Effect is H (changes the blind result or fixes a trust failure), M (improves a specific suite), or L (nice to have).

| Rank | Change | Effort | Effect | Why now | First concrete step |
|---:|---|---|---|---|---|
| 1 | Persona sheet plus fact ledger with provenance | M | H | Fixes invented facts and gives retrieval something worth retrieving | Write `eval/persona/ahsan.md` and `eval/persona/facts.jsonl`; extract 100-150 facts with source message IDs and dates; add a "known unknowns" section |
| 2 | Per-friend relationship state | M | H | Makes callbacks and open loops possible; separates relationship from facts | Add `eval/state/<friend>.json` with open loops, promises, recent topics, running jokes, tone, last seen; update after each practice session |
| 3 | Retrieval v1 with embeddings and scene-level examples | M | H | Jaccard on six-word messages is close to noise; scene retrieval preserves rhythm | Embed `friend + 4 context messages + reply`; hybrid score; retrieve 6; MMR; compare 3 vs 6 in the blind test |
| 4 | Reply policy and burst pacing | M | H | The current system cannot choose silence or send a timed burst | Label 200 decision points from raw sessions; train a small classifier; add `silence`/`reaction`/`reply`/`burst` actions and a delay scheduler |
| 5 | Link ingestion with claim extraction | M | H for link turns | The current reader cannot handle PDFs, video, or images; raw text invites invention | Add readability, `pdftotext`, `yt-dlp` captions, GitHub API; extract 3-5 claims with quotes; pass claims, not pages |
| 6 | Evaluation expansion and power | L | H | 37 items cannot distinguish 55% from chance; one grader cannot separate voice from move | 100 chat + 60 blog style items, 80 reply-selection points, 50 memory probes, 20 link probes; two graders on 50 shared items; preregister the primary metric |
| 7 | Weekly reflection summaries | M | M/H | Turns raw episodes into usable "what is going on" context | One prompt per friend per week; store a 150-word summary with links to evidence; retrieve summaries before raw messages |
| 8 | Importance scoring and decay | S/M | M | Prevents the ledger from becoming a landfill | LLM importance 1-10 at write; keep 6+; exponential decay; reset on recall |
| 9 | Fact updates and validity intervals | M | M | Friends change plans, prices, and opinions; stale facts are worse than missing ones | Add `valid_from`, `valid_to`, `superseded_by`; test a "I switched from X to Y" probe |
| 10 | Style calibration loop | S | M | The current `bro` and capitalization failures are rate problems, not prompt problems | After each batch, compare per-friend rates with Wilson intervals; edit the lane card only when outside the interval; rerun 20 items |
| 11 | Discriminator at 300+ samples | M | M | A classifier is a useful diagnostic once there is enough data | 300 real + 300 generated, conversation-level split, AUC with CI; do not use it as the primary metric |
| 12 | Long-horizon practice evaluation | L | M | Single-turn tests overstate human-likeness; drift appears over turns | 10 conversations × 20 turns, pass rate every 5 turns, callback accuracy |
| 13 | Graph memory | L | L/M now | Only pays off when facts are numerous and change often | Wait until the ledger has hundreds of rows and update probes fail |
| 14 | LoRA on chat pairs and blog posts | L | M | Buys consistency, not facts; premature until prompt and retrieval plateau | Train after the memory and pacing suites stop improving; rank 16-32, one to three epochs |
| 15 | Local model transport | M/L | H for privacy, not voice | The current baseline sends real conversations to a hosted model | Swap `opencode_client.py` for a local runtime; rerun the same prompts and compare |

The top four are deliberately not "build a bigger memory system." They are the four pieces that change what the model knows, who it is talking to, what it retrieves, and whether it speaks. Those are the failures visible in the current baseline.

### The first two weeks, concretely

**Days 1-2: persona sheet and fact ledger.** Create `eval/persona/ahsan.md` with the five blocks above. Create `eval/persona/facts.jsonl` with one row per fact:

```json
{"id":"f001","entity":"ahsan","attribute":"current_project","value":"FRCLedger","source":"data/discord/corpus/pairs.jsonl#...","date":"2026-09-18","confidence":0.9,"visibility":"global","status":"current"}
```

Extract facts from the blog posts first, because they are edited and dated. Then from the Discord pairs, prioritizing names, projects, parts, prices, grants, classes, and opinions. Do not let the model invent a fact to fill a gap. Add a `known_unknowns` list: topics where the corpus is silent. Add a strict instruction to every chat prompt: "If a fact is not in the persona sheet or the retrieved memory, do not assert it. Ask or deflect." Then run 20 fact probes before and after.

**Days 3-4: relationship state.** Create `eval/state/<friend>.json`:

```json
{"friend":"pivonka","last_seen":"2026-12-09","tone":"dry, practical","open_loops":[{"topic":"Abnova quote","status":"waiting","since":"2026-11-28"}],"promises":[{"what":"send HCB link","due":"2026-12-12"}],"recent_topics":["OT-2 gantry","pipette calibration"],"running_jokes":["15k quote"],"do_not_ask":["ELA"]}
```

Update it after each practice session with a small extraction prompt. Cap open loops at eight, expire after 30 days, and mark resolved when the topic comes up. Put the state block in the prompt after the lane card and before the examples. This is the piece that lets the clone say "did the quote come in" without being told.

**Days 5-7: retrieval v1.** Add an embedding model (a local `bge-small` or `nomic-embed-text` is enough), embed scene-level examples, and implement the hybrid score. Keep the Jaccard condition as a control. Run the current 25 chat items with 3 and 6 examples. If 6 does not beat 3, the problem is example quality, not quantity. Put the retrieved block last, after the conversation. Measure the token budget.

**Days 8-10: reply policy and pacing.** Label decision points from raw conversations. Start with a rule baseline: direct question or name mention goes to reply; media-only goes to reaction; active exchange goes to silence; otherwise reply. Measure it on 80 held-out points. Then add the classifier. Add the burst scheduler to the practice server, with a typing indicator and a delay. Compare a fixed one-message response against the policy in a small human preference test.

**Days 11-14: link ingestion and evaluation scaffolding.** Add the claim extractor and the PDF/YouTube paths. Build the new test suites as JSONL, with a `suite` field and a `split` field. Run the existing prompts through the new suites. Do not change the model until the suites are stable.

## What not to copy

- **A graph database at this scale.** Zep's gains are real on 115k-token histories. This corpus is 18k words of chat and 5k words of blog. A JSONL ledger plus embeddings is easier to inspect and debug.
- **Product memory claims as evidence.** Character.AI, Replika, Pi, Delphi, Personal.ai, and Grok publish features, not measurements. The absence of a benchmark is not proof of failure, but it is a reason to test the mechanism on this corpus rather than trust the label.
- **Relationship levels and affection scores.** Replika and Grok use progression to create attachment. The target here is a friend who knows Ahsan, not a companion who rewards the user for chatting. A level system would add a behavior that does not exist in the data.
- **Roleplay stage directions.** Asterisks, narrated actions, and "smirks" are the wrong register. The clone should send text messages, not roleplay.
- **Synthetic persona invention.** A model-generated backstory will produce confident details that are not true. The persona sheet should be extracted from the corpus and marked with sources.
- **Aggregate style stats as the only target.** STRAP's naïve copy-or-retrieve baseline shows that aggregate metrics can be gamed. A reply that copies a real message can score well on style and say nothing. The blind A/B and the content probes are the check.
- **Fine-tuning facts.** LoRA on 2.8k pairs will buy cadence and consistency. It will not reliably store a grant deadline or a part number. Facts belong in retrieval.
- **Multi-agent simulation.** Generative Agents needed a town of agents to study emergent behavior. This project needs one voice and a memory store. The simulation adds cost and a new source of drift.

## Limits

The corpus is small and skewed: 2,568 messages, 75% under ten words, four months of history, five friends, four blog posts. Most of the memory benchmarks use hundreds of sessions and thousands of questions. The results here will be noisier than the papers, and the per-friend sample sizes are small enough that a single bad batch can move the rate.

The product evidence is weak by design. Character.AI, Replika, Pi, Delphi, Personal.ai, and Grok do not publish controlled evaluations. The papers are stronger, but many are small: CharacterGLM used 10 annotators, RoleLLM used three graduate students on a 500-item subset, Stephanie2 used 12 volunteers and 247 questionnaires. The Turing test is the strongest design in this memo, and even it needed 100 games per condition to distinguish 54% from chance.

The current baseline is hosted. DeepSeek V4.1 Flash is listed as 0-day retention, but the call still leaves the machine, which breaks the project's local-first rule. That is a constraint problem, not a persona problem, but it should be fixed before the clone is used on real conversations. The baseline also runs through OpenCode, which adds about 1,100 tokens of its own system prompt before the voice prompt. That is a measurement confound: part of the output is a coding agent answering, not only the persona. A direct provider call or a local runtime would remove it.

The biggest open question is product shape. A reply bot needs a silence policy and a burst scheduler. A writing assistant needs neither. A chatbot that answers as Ahsan needs memory, abstention, and a clear disclosure that it is a clone. The research supports different designs for each. Pick one before building the next layer.

## Primary sources

Product docs and papers are linked inline. The most useful starting points:

- Character.AI memory and Lorebook: <https://blog.character.ai/memory/>, <https://blog.character.ai/lorebook/>, <https://support.character.ai/hc/en-us/articles/52739596326811-Lorebooks>
- SillyTavern card spec: <https://github.com/malfoyslastname/character-card-spec-v2/blob/main/spec_v2.md>
- Generative Agents: <https://arxiv.org/abs/2304.03442>
- MemoryBank: <https://arxiv.org/abs/2305.10250>
- MemGPT: <https://arxiv.org/abs/2310.08560>
- Zep: <https://arxiv.org/abs/2501.13956>
- Mem0: <https://arxiv.org/abs/2504.19413>
- LongMemEval: <https://arxiv.org/abs/2410.10813>
- ChatHaruhi: <https://arxiv.org/abs/2308.09597>
- RoleLLM: <https://arxiv.org/abs/2310.00746>
- CharacterGLM: <https://arxiv.org/abs/2311.16832>
- PersonaChat: <https://arxiv.org/abs/1801.07243>
- LaMP: <https://arxiv.org/abs/2304.11406>
- PersonaMem: <https://arxiv.org/abs/2504.14225>
- Turing test: <https://arxiv.org/abs/2405.08007>
- X-TURING: <https://aclanthology.org/2025.acl-long.293/>
- Stephanie2: <https://aclanthology.org/2026.emnlp-main.501/>
- PITCH: <https://arxiv.org/abs/2610.25896>
- Koala: <https://dl.acm.org/doi/full/10.1145/3708359.3712089>
- Read the Room: <https://doi.org/10.1145/3772363.3798392>
- PAN 2024: <https://downloads.webis.de/pan/publications/papers/ayele_2024.pdf>
