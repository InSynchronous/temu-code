# ai replacement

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

# Make Native Apps Great Again

## Make a desktop app, make no mistakes
How do you build a desktop app? 9/10 times a company will say "TypeScript + React + Electron.js", and we'll get another massive app that runs an entire Chromium instance using all the RAM our PC has once Sam Altman takes it all.

![Pile of RAM modules](/blog/bloat/ram.jpg)

Image: [Pile of laptop and desktop RAM modules](https://commons.wikimedia.org/wiki/File:Pile_of_Laptop_%26_Desktop_RAM_Memory_Modules.jpg), Wikimedia Commons, CC BY-SA 4.0.

And it's interesting, as this has become quite normalized, especially with the advent of AI? But can you blame people?

## Native apps are hard to make

No, like, seriously. Really hard. Imagine if you wanted to make a cross-platform app in C++, as an absolute beginner? You only have to pick a windowing library, a graphics abstraction layer, a graphics library, write a few shaders, choose a build system, choose a testing framework, and then finally wait 5 years for your slow computer to run `gcc` at `-O3` optimization.

There's an entire hour-long video on someone's complaints with C++, and the section about there being no standard way to even start building really resonates with me. Rust devs can just use `cargo build`, and start writing code. Languages aren't the focus of this post though, so I digress.

Like, it's no wonder that beginners back in the day didn't want to make apps in C++. That's why web technologies are so attractive, they're accessible to almost everyone. So the idea of taking the web and turning it into a desktop app was a no-brainer. With the release of Node.js, devs could learn JavaScript once, and apply it to both the frontend, backend, and now, use the same HTML/CSS/JS stack on desktop apps.

This ultimately led to a generation of programmers who only learned web technologies, which, although great in their abstractness, are terrible for performance. And with the rise of computing power, nobody really cared. Computers got faster, and so did the laziness of our optimization skills.

## Complexity
But do we even realize the true complexity of the software stack we run on? I'm not talking about how large Chromium is as a project, I'm talking about how insane it is that so much software is needed to get things done.

Take the `i915` kernel module for example. Most people have 0 clue what it is, but it is the fundamental driver for (legacy) Intel integrated graphics on Linux.
It's crazy to imagine that between the CPU and the internal GPU there is this entire secret language humans have come up with, so complex that it needs hundreds of thousands of lines of code, just to send signals at insane speeds, to communicate between entire cities of transistors designed just to generate pixels on the screen. It's so complex that reading the entirety of it would take roughly 2,000 to 3,300 hours (about 1 to 1.5 years of full-time, 40-hour weeks).

![Intel Wolfdale CPU die shot](/blog/bloat/die.jpg)

Image: [Intel Wolfdale die shot (E8400)](https://commons.wikimedia.org/wiki/File:Intel_Wolfdale_die_shot_(E8400)_etched.jpg), public domain.

Just think about the absurdity of that. Humans took rocks, made them think, and then invented 1,000-page manuals to make parts of them think, and then implemented them into thousands of lines of code, running millions of times per second.

You only appreciate these things when you work low-level and try learning about operating systems development. Learning about these things really changed my worldview on how complex the systems we use are. I can't put into words how crazy it is that humans did this, and even more so that 99.9% of people don't even know what I'm talking about.

### the chain of software
When you do 1+1 in Python, what happens? Well, first, your keyboard signal travels through the motherboard into the CPU, where the peripheral driver handles it, and possibly triggers an interrupt, which the CPU then pauses to read, goes through the Linux kernel stack, puts your input into stdin, and then into Python, where it then allocates memory through the kernel for your operation, before finally adding 1+1 together, using machine code which the ALU on your CPU executes.

The more steps there are to a process, the more complexity there is. In the case of Python, the reason why it's quite slow is the immense amount of clock cycles that need to happen between you pressing Enter and Python printing out the result. This is unlike other languages like C++, where your code is compiled down to machine code which for the most part runs directly on the CPU (obviously your syscalls go through the Linux kernel).

You can imagine now, how much "bloat" there must be, if you have to go through a JavaScript framework, before going into the **MASSIVE** 35 million LoC codebase of Chromium, to JIT-compile your JavaScript before going through like 500 internal steps probably before running the operation on the hardware.

### ok but is everything bloat then?
No. And there's an important distinction between admiring complexity and unnecessarily creating it. For many things, it does help to have complexity.


People often point out that the Apollo rockets landed humans on the moon with 4KB of RAM and 80KB of ROM whenever pointing out software bloat, but they fail to see the tradeoff between software complexity and time saved.

![Apollo DSKY](/blog/bloat/dsky.jpg)

Image: [Apollo DSKY](https://commons.wikimedia.org/wiki/File:Apollo_DSKY_CHM.agr.jpg), Computer History Museum, CC BY-SA 4.0.

It's much easier to write 1+1 in Python than it is to spit out the sequence of 1s and 0s to create a bootable .bin file that runs the operation on the CPU directly. And that's fine.

But the important distinction is that not everything has to be complex and bloated.

## solution
The main problem with making more direct pieces of software that go around massive layers of bloat and are more "direct" is that they come with the tradeoff of being harder to implement.

But it doesn't have to be this way. With the era of AI, it isn't impossible to rewrite entire codebases from one language to another. Tasks that take days can be done in minutes.

Take Discord, probably the most used Electron app out there. Recently (likely using AI), they are working on a developer build written entirely in Rust, which has proven itself to use significantly less RAM and CPU than the former Electron version.

![Rust logo](/blog/bloat/rust.png)

Image: [Rust programming language logo](https://commons.wikimedia.org/wiki/File:127-1276589_rust-programming-language-logo.png), Wikimedia Commons, CC BY-SA 4.0.

We don't need to have massive Electron whales anymore if the "difficulty" of writing native apps is solved. This notion also applies to other fields. Some ML researchers are experimenting with going around PyTorch and using AI to write CUDA kernels directly, finding better performance gains.

![Nvidia Quadro P1000](/blog/bloat/gpu.jpg)

Image: [PNY Nvidia Quadro P1000](https://commons.wikimedia.org/wiki/File:PNY_Nvidia_Quadro_P1000.jpg), Wikimedia Commons, CC BY-SA 4.0.

## conclusion
Apps these days are really bloated. They rely on an insane amount of technology, always more than the developer can even recite (which is ok), but recently it's been getting out of hand.
Nobody wants another Electron app that uses 8GB of their RAM idling, especially in a world where RAM and other computer parts are getting quite expensive. It's finally time to return to
native apps, and I hope more companies choose to go down Discord's path of transitioning to one.

# c++ is awesome

C++ is like really really really good. As a hobbyist programmer who does tons of recreational programming for fun, I find C++ really fun to write.
Programming is really an art. It's like tending to a zen; keeping everything in order and in line.

## background

I first learned how to write code in Python3 in ~2023, and I sucked at it. I had no clue how OOP worked, how most Python features worked, and how I could write meaningful things.
I remember my progression quite vividly though:

Turtle (drawing) ==> Sockets (http) ==> Bottle (wsgi) ==> Flask (wsgi framework for the web) ==> My own crappy web framework ==> LeetCode

It was quite fun, but the code I wrote was TERRIBLE!!! Like horrible. Horrific. I have no clue how I even got to making such projects without any good knowledge of Python3.
But honestly, I learnt a lot. I learned how the web works internally, how HTTP works, how websites and APIs function, and at the time, nothing was cooler than selling Minecraft servers by reselling VPS(s).

It was also around this time that I started to use Vim (later switched to Neovim), which I still use today as my primary text editor.

Here is some terrible code I wrote before:

```python3
if cookie and not negative_auth: # Only raise an error if negative auth is not present
	token = request.cookies.get(cookie)
	if not token:
		if error:
			return error()(environ, start_response)
		rsp = Response(f"Error: No JWT found in the '{cookie}' cookie")
		return rsp(environ, start_response)
elif not negative_auth: # Only raise an error if negative auth is not present
	token = request.headers.get("Authorization")
	if not token:
		if error:
			return error()(environ, start_response)
		rsp = Response("Error: No JWT token found in the Authorization header")
		rsp.status_code = 400
		return rsp(environ, start_response)
	if token.startswith("Bearer"):
		token = token[7:]

if not authorization._verify(token) and not negative_auth: # Only raise an error if negative auth is not present
	if error:
		return error()(environ, start_response)
	rsp = Response("Error: Invalid signature in token")
	rsp.status_code = 403
	return rsp(environ, start_response)

# Finally, check to see if the JWT requirements are met
if negative_auth or not jwt_require:
	return []
```

## larping C
C was a language I saw in videos all the time and in programming manuals. I always understood how the syntax of it looked, but I had no idea about advanced concepts like memory management and arrays. I, however, with full confidence, went around telling people how fluent I was in C.

I had some experience writing it too, mostly from Botball (robotic educational curriculum). But the thing is, I wasn't doing much in C, just calling functions and printing values.
I had understood the idea of OOP in Python, so I did try some C++, but again, I wasn't doing much.

Eventually, I put more thought into C, and made an HTTP server in C (September 2024), [ahsan-http](https://github.com/InSynchronous/ahsan-http), to get recruited into a different robotics team, to prove my knowledge in the C programming language. I ended up becoming a lead programmer on that team in my first year.

![ahsan-http repository card](/blog/cpp/ahsan-http.png)

Image: [ahsan-http](https://github.com/InSynchronous/ahsan-http), GitHub repository card.

It was pretty terrible though. I understood the concepts behind memory management and pointers, but I wrote such terrible implementations. Similar to Botball, I also did some hardware projects
using Arduinos and ESP32 boards, which I programmed using .ino files (compiled to .cpp files that call `while (1) {loop();}`). Again though, I wasn't doing anything meaningful to ever learn something new.

![ESP32 development board](/blog/cpp/esp32.jpg)

Image: [ESP32 Dev Board](https://commons.wikimedia.org/wiki/File:ESP32_Dev_Board.jpg), Edwiyanto, CC BY-SA 4.0.

## get gud

Over the years, I accumulated a bunch of general knowledge about how computers work, the kernel, the operating system, ring 3 vs ring 0, assembly, compilation, and the idea of classes just being structs but with nicer syntax.

I realized that the only way to get better is to go and do something harder than I've ever done before. I had previously failed to make a raytracer in Python. I got (kinda) far, but I got a bug that returned just a black screen and I gave up.

From there, everything was great.

Moving on from that, I decided to try to make it again a few years later in C++. That was in the beginning of 2026.

![Raytracer scene](/blog/cpp/raytracer.jpg)

Image: [raytracer](https://github.com/InSynchronous/raytracer), final render.

## rendrX, and breaking the barrier of 3D graphics.

I really wanted to learn 3D graphics programming my entire life. My first serious attempt was on a kids' programming website known as Scratch.

@scratch[736730968]

@scratch[736732567]

This was in 2022. I'm serious. (I was 10 years old).

I always watched videos online about how hard OpenGL was, so I said screw it, let's make Minecraft from scratch.

I pushed myself to do something I never did before, and I reaped the benefits. I went from knowing basically nothing about OpenGL to having a full multithreaded pipeline with actual game mechanics.

![rendrX running](/blog/cpp/rendrx.jpg)

Image: [rendrX](https://github.com/InSynchronous/rendrX), voxel engine.

## beauty of object-oriented programming

One of the things I really started appreciating as I got better at C++ was object-oriented programming. I had technically understood OOP since Python, but I don't think I ever truly understood *why* it was useful.

Previously, my code was just a bunch of functions calling other functions, passing around variables, and hoping everything worked. As projects got bigger, this became increasingly difficult to manage. I'd have data scattered everywhere, functions that depended on other functions, and changes in one part of the code randomly breaking something completely unrelated.

C++ really changed the way I thought about programming.

The idea that you could encapsulate data and the operations that act on that data into one self-contained object was genuinely fascinating to me. Instead of having to keep track of a million different variables, I could create an abstraction that represented something in my program.

Take a game engine, for example. You have a `Camera`, a `Mesh`, a `Shader`, a `Material`, etc. Each of these objects has its own responsibilities, its own data, and its own interface. I don't need to know how a `Mesh` internally manages its vertex buffers to use it. I just need to know what it exposes.

And that's probably my favorite thing about OOP: **abstraction**.

I think there's something really beautiful about being able to write code that almost reads like you're describing the actual system you're building. Rather than thinking about individual memory allocations, function calls, and implementation details, you're thinking about the relationships between objects and how they interact.

Of course, C++ also makes it very easy to shoot yourself in the foot. Pointers, references, object lifetimes, constructors, destructors, copy semantics, move semantics... there's an absurd amount of complexity hidden behind what initially looks like a simple class declaration.

But that's part of the fun, honestly. The more I learned, the more I realized how much there was left to learn.

I also started appreciating that good code isn't necessarily code that works. It's code that makes sense, is maintainable, and doesn't make you want to throw your computer out of a window six months later when you come back to it.

Programming really is an art. And C++ gives me an incredible amount of freedom to express that art.

## conclusion

C++ taught me the beauty of coding. It went from a chore to a zen task I liked doing. It was nice to make graphs of OOP inheritance and nice to brainstorm the best design pattern to use for the task at hand. It helped me grow from a struggling skid to understanding the fundamental theory behind the design of programming and re-sparked my liking for recreational programming.

# networking is fun

I recently got into the practice of homelabbing, but don't have that much money. Networking as a concept always piqued my interest, as I've always found the way computers connect cool and intuitive.

I remember watching all of [NetworkChuck](https://www.youtube.com/@NetworkChuck)'s [CCNA](https://en.wikipedia.org/wiki/CCNA) prep videos when I was like 12 (before he made larp skid videos to sell more coffee), and I honestly loved the process. In fact, I genuinely used [Kali Linux](https://www.kali.org/) for like a good year (seriously).

I learned almost everything there was to know about networking, and found it really cool to understand how every computer connects to every other computer.

## crash course

Your device is connected by Wi-Fi or Ethernet and goes through some kind of network switch, which allows it to communicate with other devices on your LAN (local area network).
But when you try to visit a website that lives outside of your local network, aka when the IP isn't a local one like [10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16](https://datatracker.ietf.org/doc/html/rfc1918), your switch sends it up to something called a router. The router **has a global IP** and uses [BGP](https://en.wikipedia.org/wiki/Border_Gateway_Protocol), which allows it to communicate with other routers that also have their own global IP addresses. Then, the router belonging to the website has a [port forwarding](https://en.wikipedia.org/wiki/Port_forwarding) setup, where their global IP:80 is forwarded to a LAN IP like 192.168.1.25:80 (on their network). The distinction here is that a LAN IP means a completely different thing on every network; it's only a local identifier. It's like how many houses can have the same house number, depending on what street they're on. Also, most modern internet providers probably provide you with a box that handles everything: wireless access point (Wi-Fi), switch, router, all in one unit.

![TP-Link router](/blog/networking/router.jpg)

Image: [TP-Link TL-WR740N router](https://commons.wikimedia.org/wiki/File:TP-Link_TL-WR740N_router_HS1.jpg), Hayden Schiff, CC BY 4.0.

## get mogged

Well, there are tons of people out there who find this stuff pretty interesting. See, let's say you want to host something, such as a separate server to run your various tasks:

- Minecraft server
- remote storage
- API server
- spare computer to do stuff on
- home automation (actually probably don't do this one)

Except it's not that simple, and there are some "hobbyists" who be out here spending thousands on expensive [Ubiquiti](https://www.ui.com/)-branded switches, massive UPS battery banks, genuine server equipment, massive server racks, hundreds on fiber-optic cables.

And honestly, most of this is a complete waste. Why on earth would you seriously need a 100 Gbps link between your laptop and a Raspberry Pi with like a singular Minecraft server on it?

Like there are some insane homelab setups out there. But I find most of it pointless.

![Server rack](/blog/networking/rack.jpg)

Image: [19-inch rackmount Ethernet switches and patch panels](https://commons.wikimedia.org/wiki/File:19-inch_rackmount_Ethernet_switches_and_patch_panels.jpg), Dsimic, CC BY-SA 4.0.

### 48gbps switches

WHY? Your NAS Ethernet port is like 10 Gbps MAX, your Raspberry Pi even worse, and your ancient server you got off eBay for around $10 with a legacy network card ain't doing that much either.
I understand that most integrated all-in-one router-modems don't have that many Ethernet ports, but it gets to a point where the bandwidth is just useless.

### Rack Mounted UPS

You aren't running a data center with a massive diesel generator in your garage. Like seriously. Unless you're running something incredibly critical that could cause lots of harm if a power outage happened, there's almost no point in buying one.

### enterprise-grade firewall

Again: who are you defending against? Unless you're running a [Cloudflare](https://www.cloudflare.com/) at home kinda thing, I don't see any point in buying an entire box just for firewall acceleration.

> [!NOTE] 
> if you want to set up a VLAN, such that devices connected to it can only see devices in that subnet, you usually can't just use a modem and either need a router or a firewall.
> tbh you can just use any old machine and run it as a router

### is this cope?

Yes. The people who buy these things know it. It's a hobby, and they have the money to spend on it. I mean, who wouldn't want a really expensive sports car? Who wouldn't want to pretend to own a data center with top-of-the-line equipment?

I'm a student, and I don't have that much money to spend, so yeah, this is cope I guess.

## port forwarding

But unlike what I said above, I do have some serious needs for a homelab. Firstly, I'm pretty scared of port forwarding. After being insanely fearmongered by every website online telling me how dangerous it is, I grabbed a Raspberry Pi, downloaded the latest image, set up SSH keys, and port-forwarded out of my router.

**[1 WEEK LATER]**

Somehow, the Pi decided to send a request to some random Chinese server, which managed to trigger the firewall built into my home router, sending a notification to my parents, who were wondering what happened and thinking I was pirating something without a VPN and downloading viruses. Except I never went to that website; it was the Pi that did the lookup.

Looking at the logs, I saw some requests, mostly from bots trying to SSH into my Pi (all failed), and when I had port 80 open, a few Google indexing bots.

![Raspberry Pi 5](/blog/networking/raspberry-pi.jpg)

Image: [Raspberry Pi 5](https://commons.wikimedia.org/wiki/File:Raspberry_Pi_5_Board.jpg), SimonWaldherr, CC BY-SA 4.0.

And to make matters more fun, in the modern age, I always hear about some game-changing [CVE](https://www.cve.org/) that affects an insane amount of people. Some include:

- [php2shell](https://ubuntu.com/blog/php2shell-vulnerability-fixes-available)
- [OpenSSH password glitch](https://www.cve.org/CVERecord?id=CVE-2026-123158)
- [Linux kernel timing glitch](https://www.cve.org/CVERecord?id=CVE-2025-38352)
- [xz-utils](https://www.cve.org/CVERecord?id=CVE-2024-3094) (ah almost almost almost)

### "tailscale"

The concept is simple: [Tailscale](https://tailscale.com/) provides you with a VPN that you and your other devices connect to, regardless of their LAN, and you can communicate with them as if they were on your LAN.

It's pretty good since that means you have 0 exposed ports, and Tailscale handles all the routing for you.

Except for the fact that you don't own the server, Tailscale does, and their free tier, although pretty lenient, is not infinite. You also get limited bandwidth (somewhat).

### self host

Well, what if instead of having a bunch of dangerous ports open, you use an ultra-hardened Linux kernel, a distro set to automatically update, and only one port open.
The concept is the same as Tailscale, but instead you create a VPN yourself on your network. That way, it functions similarly to Tailscale, but you OWN the network.
Most people use a tool called [WireGuard](https://www.wireguard.com/) for this. It's a pretty famous VPN protocol.

That way, you can be on the other side of the world and still use your home IP and securely access your local devices (servers and stuff).
And the devices don't even have to be connected to the same LAN as your WireGuard VPN server; they can be on the other side of the planet on a totally different LAN.

### static ip

Most ISPs do not give you a static IP; rather, they give you a dynamic one. I'm lucky to have an ISP that at least gives me an ENTIRE IP rather than pooling it with other customers.
Even though it's a dynamic one, meaning it can change, you can just use a service like [DuckDNS](https://www.duckdns.org/), which lets your server tell DuckDNS when your IP changes, so DuckDNS can update what your domain's DNS records point to.

## setup

I have a Raspberry Pi set up that runs WireGuard, which I then port-forward through my router on a UDP port. Then, my domain uses DuckDNS to point to my router's public IP (added benefit of not letting the world know what my IP address is), which allows me to access my WireGuard VPN from anywhere in the world, even when my IP changes.

![WireGuard setup with the personal laptop at home](/blog/networking/setup.svg)

Diagram: the personal laptop at home is just another device on the LAN. ([full size](/blog/networking/setup.svg))

Inside my LAN, I have my old laptop set up to function as a server, plugged into AC power, with the power settings set to bypass the battery. I use this laptop to run most of my agents remotely and also run other fun shenanigans like a Minecraft server and other personal services.

What's cool is that I can also use my personal laptop (not the plugged-in one) as a server when my agents need more powerful compute, since WireGuard works both ways, regardless of where my devices are. It's like all my electronics are on the same LAN, like one big happy family (:

This also allows me to tap into my systems from my phone when I'm outside on cellular data.

![WireGuard setup with the personal laptop off-site](/blog/networking/setup-remote.svg)

Diagram: the same laptop off-site joins the WireGuard tunnel and gets 192.168.1.21. The old laptop can reach it there. ([full size](/blog/networking/setup-remote.svg))

## future

Self-hosting gives me a lot of power. Rather than spending 5 bucks a month on compute from some [VPS](https://en.wikipedia.org/wiki/Virtual_private_server) provider, I can just reuse leftover electronics in my house as servers.

I have some goals for the future. These mostly center around the fact that this only lets **ME** connect to the server, rather than other people who may need to access my resources. These include:

- [Kubernetes](https://kubernetes.io/) load balancing
- web server with port 443 actually exposed (in case my websites need some server to do stuff)
- exposed Minecraft server linked to a subdomain
- email server
