---
title: ai replacement
date: 2026-12-09
summary: are we destined to replace intellectualism by machinery?
tags: [ai]
---

## ai is powerful

AI is getting really good. Like to the point it can automate your ENTIRE job kind of good. I hear a lot of intellectual debate about AI being used as a tool, and one statement sticks out to me:

```
I use AI to write the complex code, while I make the architectural decisions.
```

I find this statement intellectually dishonest, because it's stupid to pretend AI can't make architectural decisions in a juxtaposition where you say it is capable of writing complex code.

It's only a matter of time before AI models get good enough that the interface problem isn't an issue, and employers will just start using "autonomous agents", or "bots".

I find the term "bot" interesting, because in recent months we've been seeing AI companies really try to get as adjusted to this idea of AI coworkers. Think GrokBot, OpenAI Dots, Muse, etc.

I think it's becoming quite clear that they are developing AI capable of "replacing people", and they want us to be adjusted to it?

![Transformer architecture diagram](/blog/ai-replacement/transformer.png)

Image: [The Transformer model architecture](https://commons.wikimedia.org/wiki/File:The-Transformer-model-architecture_(2017,_color).png), Wikimedia Commons, CC BY-SA 3.0.

Rather than telling your coworker to go prompt Claude to fix something, you just tell an AI agent to do it itself.

It can be easy to go down this route of thinking and conclude that intellectualism is dead, and all STEM fields will be replaced by AI robots *eventually*, and that it's inevitable to spread to other fields *eventually*. However, thinking about this more, I truly believe that this notion is the incorrect way to go about this.

### riemann

It seems more and more, with the power of AI, that tasks that previously required lots of intelligence can be automated by a machine.

We are also seeing AI complete tasks that humans also weren't able to complete. The Riemann Hypothesis predicts that all* zeros of the Zeta function ζ(s) lie on s = 1/2:

![Riemann zeta function surface](/blog/ai-replacement/zeta3d.png)

Image: [Riemann zeta function](https://commons.wikimedia.org/wiki/File:ZetaFunction.png), public domain.

*nontrivial zeros, the ones that are not obvious, like s < 0*

For years, humans observed this, and yet we still couldn't mathematically prove it. However, only ~2 months after OpenAI claimed to have solved the Navier–Stokes problem, the Riemann Hypothesis was proven by Anthropic.

![Kármán vortex street, a Navier–Stokes flow simulation](/blog/ai-replacement/vortex.jpg)

Image: [Kármán vortex street](https://commons.wikimedia.org/wiki/File:Vortex-street-1.jpg) from a Navier–Stokes CFD simulation, Wikimedia Commons.

### CVEs

We're seeing an unprecedented surge in discovered vulnerabilities in major projects. From critical programming languages like PHP to OpenSSH to the Linux kernel, AI is discovering bugs and exploits in almost every large project. Many companies internally use AI tools to discover exploit vectors in their software before bad actors do.

![Data center server room](/blog/ai-replacement/datacenter.jpg)

Image: [Data center](https://commons.wikimedia.org/wiki/File:BalticServers_data_center.jpg), BalticServers, CC BY-SA 3.0.

The magnitude of these discoveries is insane. **70% of the web runs on PHP.** And AI agents discovered that there was a way to get shell on any PHP server (until it got patched).

![PHP logo](/blog/ai-replacement/php.svg)

Image: [PHP logo](https://commons.wikimedia.org/wiki/File:PHP-logo.svg), Wikimedia Commons.

## tool theory (hope)

Say a company has to ship 10 features a month, and they have 10 devs producing 1 feature per month. However, with AI, let's say 1 dev can write 10x the code they normally could.

```
Now that means 1 employee is shipping 10 features, leaving 9 unemployed, right?
```

However, we know this isn't true, since generally speaking, more features means more product means more profit, and assuming there is an infinite, never-ending demand for product, 10 devs shipping 10 features means you're shipping 100 features, which is better than a competitor not using AI.

And the notion there needs to ALWAYS be demand for it isn't true either. People pick the better product. If a product has more features, they choose that over a product with fewer features.

### midlevel management

What I described above may be counterintuitive to the first section, but I think there's an important notion to take into consideration:

Midlevel managers, especially nontechnical ones, have the job of orchestrating engineers to accomplish tasks that their boss told them to make. A midlevel manager doesn't decide the tasks. Their manager does, and their job is just to keep their engineers at work.

![Industrial organization chart, 1921](/blog/ai-replacement/orgchart.jpg)

Image: [Industrial organization chart, 1921](https://commons.wikimedia.org/wiki/File:Industrial_Organization_Chart,_1921.jpg), public domain.

If that sounds like coding using an agentic harness to you, then you see how the corporate structure in most companies is likely going to fall apart.

Is engineering likely going to become less technical work and more prompting? Yes, 100%. If engineers are going to be replaced by AI bots, midlevel managers would be replaced first.

### but what about bots?

You may recall that in the first paragraph I said: what's the point of hiring people to prompt, if we can just have smarter AI **prompt itself**?

The idea of an AI bot coworker being capable of doing most tasks a human can on a computer — capable of joining your daily standup meetings and all — sounds like replacement.

### erm actually ai isn't good enough

I hear this comment a lot. It's both true and false at the same time, because it's vague. Yes, it's true AI isn't there yet, 100%, and LLM scaling is still unsolved, so we don't know if it continues to improve itself, but the idea that "I write better code than AI", or "AI only writes slop and makes shitty art **only**", is a terrible mentality to have, and you will end up left behind.

## ok so where's the future?

There are a few schools of thought on this matter. One group seriously thinks that we will achieve a superintelligent AGI that will replace all tasks, and we'll all live happily ever after on Universal Basic Income with robots doing all the chores. Another group thinks that LLM improvements will plateau and AI will become so expensive we'll go back to normal, and another thinks AI will replace all STEM jobs first and there's no point in seeking intellectual ability.

### "ai not good" or "ai do everything for me and we live happily ever after"

The first two, for obvious reasons, are incredibly stupid. As long as there is human want, greed, and needs, we will never just settle down and live a simple life as equals. As long as someone has something that someone else doesn't, there will be an economy in some way. And secondly, betting on AI failing all of a sudden is a terrible idea, and will only set you up to be railroaded by people that do use AI in your career.

And you'd be surprised. I have a family member who works in the finance field, and has coworkers that don't use AI, for the most stupid reasons:

- AI is faster but I need to stay sharp (data input task, btw)
- AI is bad at its job (used GPT-3 once, produces worse quality work than all their coworkers alone)
- AI is a scam that will eventually become so expensive we won't have it, so let's not get reliant on it (just ridiculous. The economics of AI are quite viable)
- AI can't fully automate my job *yet* (again, does data entry on spreadsheets)

But the first and third opinions have one flaw in common: they fail to see **society will always have room for improvement and will always come up with problems.**

### imagine

Let's say somehow we have an AI bot system capable of replacing a human employee. It can be anything: a software engineer, PCB designer, anything your mind can come up with. It theoretically costs less to run than the salary of the engineer you hire.

**What happens to the millions of engineers out there?** See, that's the thing, AI isn't just a tool for large companies anymore. In fact: **AI is the great equalizer.**

Back then, if you wanted to make a game engine from scratch, it would take you months of work, possibly multiple engineers, and tons of investment money. Today, with AI, an individual with little experience can build an entire engine, just by prompting some form of AI. It's getting crazy.

![Can AI Make a Game Engine? — The Cherno](/blog/ai-replacement/cherno.jpg)

Video: [Can AI Make a Game Engine?](https://www.youtube.com/watch?v=R_uf5OfMGio) — The Cherno.

And because of this, **everyone** is now capable of developing insane things. This means more startups, more opportunity to solve **problems**, more **competition**.

And what distinguishes one AI user from another is their intellect. A "higher-IQ"* prompter with better spatial reasoning, fluid reasoning, and memory is capable of using it more effectively.

*IQ is not a great measurement, and I'm aware of this. A person who is incredibly good at math can often have the same intellect as someone who is incredibly good at English Language Arts, as both require lots of reasoning and "intellectual" capability.*

The reality is, humans will always create problems for themselves to solve, and thereby create jobs to fill.

The important nuance here is that the shift to "superintelligent" agents will be gradual. The idea that everyone gets fired overnight and has to create their own AI startup is NOT what I'm saying.

It's a gradual shift, and that means there's time for the world to restructure. Companies will likely still hire people, as intellect is still valuable. Someone has to come up with ideas. Someone has to dictate an AI bot to do tasks.

The reality is, as long as humans feel inconvenienced, there will be problems and jobs to fill.

AI provides humans with the capability to achieve things they couldn't before.

Jobs will be less about memorization of "industry ball knowledge," but they won't disappear; rather, with AI, more jobs will appear, simply because the average human is now more capable of doing something than ever before.

## the future

Take the English vs math savant example. They may be great at their field, yet terrible at each other's. With AI, memorizing everything — like the syntax of a specific language or the entirety of some programming language — is no longer important. The only thing that can distinguish you in a world of AI users is your own intellect.

![Deep Blue versus Kasparov, 1996](/blog/ai-replacement/deepblue.jpg)

Image: [Deep Blue versus Kasparov, 1996, Game 1](https://commons.wikimedia.org/wiki/File:Deep_Blue_versus_Kasparov,_1996,_Game_1.gif), CC0.

You may recall that I said at the start that the architect notion is wrong. Well... I should rephrase. The idea of micromanaging AI because your architectural knowledge reigns supreme isn't going to work in the near future. But leveraging AI tools to solve problems and create *value*? That's not something that can be replaced.
