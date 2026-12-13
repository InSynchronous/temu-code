---
title: c++ is awesome
date: 2026-12-10
summary: From pretending to know C to writing a raytracer and a voxel engine.
tags: [c++, programming]
---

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
