---
title: networking is fun
date: 2026-12-10
summary: Homelabbing on a student budget: WireGuard, DuckDNS, and why you don't need a rack.
tags: [networking, homelab]
---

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
