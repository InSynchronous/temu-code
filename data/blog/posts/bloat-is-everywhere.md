---
title: Make Native Apps Great Again
date: 2026-12-09
summary:
tags: []
---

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
