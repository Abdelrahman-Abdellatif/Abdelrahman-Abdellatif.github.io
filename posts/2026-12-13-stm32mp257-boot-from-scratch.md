---
title: Booting the STM32MP257F-DK From Scratch, ROM Code to U-Boot
series: Embedded Linux Series
part: 1
date: 2026-12-13
slug: stm32mp257-boot-from-scratch
tags: TF-A, OP-TEE, U-Boot, STM32MP2, Boot chain
chain: ROM code, BL2, BL31, BL32, BL33
description: Build every boot stage of the STM32MP257F-DK yourself (TF-A, OP-TEE and U-Boot), flash them to an SD card and reach the U-Boot prompt. Every command, in order, with the real problems I hit.
---
بسم الله الرحمن الرحيم

In this post we build every boot stage of the STM32MP257F-DK ourselves (TF-A, OP-TEE and U-Boot), copy them to an SD card, and watch our own U-Boot start on the serial console. Every command is here, in order, and every step tells you what you should see.

## What you will build

A boot chain made only of files you compiled yourself:

- BL2 and BL31 from Trusted Firmware-A (TF-A)
- BL32 from OP-TEE
- BL33 from U-Boot
- One FIP file that holds everything except BL2

At the end the serial console shows the `STM32MP>` prompt.

## What you need

- An STM32MP257F-DK board
- A microSD card and a card reader for your PC
- A USB cable for the ST-LINK port of the board (this gives you the serial console)
- A PC with Ubuntu 24.04 and an internet connection, with at least 5 GB of free disk space
- An SD card that already has ST’s Starter Package image on it. We keep its partitions and only replace the boot files (step 10 explains why)

## The big picture

This is the path from power on to U-Boot:

```
Power on
  → ROM code      (inside the chip, cannot be changed)
  → BL2           (TF-A first stage, runs from SYSRAM)
  → BL31          (secure monitor, EL3)
  → BL32          (OP-TEE, secure OS)
  → BL33          (U-Boot, non-secure)
  → Linux         (next part of the series)
```

How the chip starts:

- The chip resets into the ROM code of the Cortex-A cores.
- Core 0 runs the boot sequence. Core 1 waits in a holding pen loop.
- The ROM code loads the TF-A image from the SD card into the small internal SRAM.
- The ROM code only accepts an image that has an STM32 header. The TF-A build adds this header for us (the tool is called stm32image).

### What are BL2, BL31, BL32 and BL33?

The name means boot loader stage number N.

| Stage | Role | Where it runs | How long it lives |
|---|---|---|---|
| BL2 | First stage bootloader (FSBL). Starts the clocks and the DDR RAM. Loads the other images into DDR. | Secure, from SYSRAM | Runs once, then it is finished |
| BL31 | Secure monitor. Switches between the secure and non-secure worlds. Handles power states. | EL3 | Stays in memory while the system runs |
| BL32 | Secure OS. Here it is OP-TEE. Runs trusted applications and secure services. | Secure EL1 | Stays in memory while the system runs |
| BL33 | Second stage bootloader (SSBL). Here it is U-Boot. Loads Linux. | Non-secure (EL2 by default) | Ends when Linux starts |

The order inside the chain: BL2 loads BL31, BL32 and BL33 into DDR and jumps to BL31. BL31 starts OP-TEE first. When OP-TEE has finished its setup, it hands control back and BL31 starts U-Boot.

### What is the FIP?

FIP means Firmware Image Package. It is one file (fip.bin) made of a table of contents plus several binary blobs. Each blob has a UUID that says what it is.

Why do we need it? The ROM code is simple. It only knows how to load one small thing (BL2) into SYSRAM. BL2 is small and cannot carry everything. So all the other images are packed into the FIP, stored in their own partition, and BL2 reads that partition and copies each image into DDR.

Inside our fip.bin:

- BL31 (bl31.bin) and its device tree
- BL32: OP-TEE (tee-header_v2.bin and tee-pager_v2.bin)
- BL33: U-Boot (u-boot-nodtb.bin) and its device tree (u-boot.dtb)
- The fw-config device tree
- The DDR PHY firmware (lpddr4_pmu_train.bin)

So two files go to the SD card:

| File | Partition names on the ST card | Who loads it |
|---|---|---|
| tf-a-stm32mp257f-dk.stm32 (BL2 plus STM32 header) | fsbla1 and fsbla2 | ROM code |
| fip.bin (everything else) | fip-a and fip-b | BL2 |

### What are the privilege levels?

| Level | Privilege | Typical software | Notes |
|---|---|---|---|
| EL0 | Unprivileged | User applications | Cannot configure the MMU. Asks the OS for help with system calls. |
| EL1 | Privileged | OS kernels (Linux, or the secure OS) | Manages page tables, interrupts and drivers for its own world. |
| EL2 | Hypervisor | Virtual machine monitor | Optional. U-Boot runs here on this board. |
| EL3 | Secure monitor | TF-A BL31 | Highest level. The only level that switches between secure and non-secure. |

### Why two extra projects: DDR PHY firmware and SCP-firmware?

- **DDR PHY firmware.** The LPDDR4 RAM must be trained before it works. BL2 uses ST’s lpddr4_pmu_train.bin for this.
- **SCP-firmware.** On STM32MP2, U-Boot and Linux cannot touch some clocks and resets directly. They ask the secure side through SCMI, and OP-TEE answers. OP-TEE uses the SCP-firmware project as its SCMI server. Without it the board resets in a loop (see the troubleshooting table).

## Our folder plan

We keep three things apart: the compiler, the source code, and the final output files. Every build step ends by copying its result into its own folder under out/.

```
~/stm32mp2-boot/
  env.sh            (sets PATH and WORK for every new terminal)
  toolchain/        (the cross compiler)
  src/              (every git clone)
    u-boot/
    SCP-firmware/
    optee_os/
    arm-trusted-firmware/
  out/              (final files only)
    uboot/
    optee/
    tfa/
    sd-backup/
```

## Step 1: Install the host packages

These are the tools that the builds need on your PC.

```bash
sudo apt update
sudo apt install -y git build-essential make bison flex bc libssl-dev libgnutls28-dev libncurses-dev python3 python3-dev python3-setuptools python3-pyelftools python3-cryptography swig device-tree-compiler uuid-dev gdisk picocom wget xz-utils gcc-arm-none-eabi
```

Check the 32-bit compiler (OP-TEE needs it):

```bash
arm-none-eabi-gcc --version
```

You should see a version line, for example 13.2.1.

## Step 2: Install the cross compiler and set the PATH

Your PC is x86 and the board is 64-bit Arm. So we need a cross compiler: a compiler that runs on your PC and makes code for the board. We use the Bootlin aarch64 glibc stable toolchain.

Create the folder plan and download the compiler:

```bash
export WORK=$HOME/stm32mp2-boot
mkdir -p $WORK/toolchain $WORK/src $WORK/out/uboot $WORK/out/optee $WORK/out/tfa $WORK/out/sd-backup
cd $WORK/toolchain
wget https://toolchains.bootlin.com/downloads/releases/toolchains/aarch64/tarballs/aarch64--glibc--stable-2026.08-1.tar.xz
tar xf aarch64--glibc--stable-2026.08-1.tar.xz
```

If the link no longer works, open toolchains.bootlin.com, pick architecture aarch64, libc glibc, and the stable version, then download the tar.xz from there. If your version differs, change the folder name in the next commands.

Now save the settings in a small file, so every new terminal can load them with one command:

```bash
cat > $WORK/env.sh <<'EOF'
export WORK=$HOME/stm32mp2-boot
export PATH=$PATH:$WORK/toolchain/aarch64--glibc--stable-2026.08-1/bin
EOF

source $WORK/env.sh
aarch64-buildroot-linux-gnu-gcc --version
```

You should see a line with aarch64-buildroot-linux-gnu-gcc and version 15.3.0. The export only lasts for the current terminal, so run `source ~/stm32mp2-boot/env.sh` in every new terminal before you build.

The compiler name has a prefix, aarch64-buildroot-linux-gnu-. Every build below passes this prefix in a variable called CROSS_COMPILE.

## Step 3: Check your setup

```bash
source ~/stm32mp2-boot/env.sh
echo $WORK
ls $WORK
which aarch64-buildroot-linux-gnu-gcc
```

You should see the folders toolchain, src, out and the file env.sh, and a path inside toolchain for the compiler. If the last command prints nothing, the PATH line is wrong. Fix that before you go on.

## Step 4: Build U-Boot (BL33)

U-Boot is the last stage of our chain, but we build it first because it is the simplest.

```bash
source ~/stm32mp2-boot/env.sh
cd $WORK/src
git clone --depth 1 --branch v2026.10 https://source.denx.de/u-boot/u-boot.git
cd u-boot
make stm32mp25_defconfig
make -j$(nproc) CROSS_COMPILE=aarch64-buildroot-linux-gnu- DEVICE_TREE=stm32mp257f-dk all
```

What each part does:

- `--depth 1` downloads only the newest commit, so the clone is small and fast.
- `--branch v2026.10` picks a release tag. Always build a known release, not random master. Our boot log shows U-Boot 2026.10.
- `stm32mp25_defconfig` loads the default settings for the STM32MP25 family.
- `DEVICE_TREE=stm32mp257f-dk` picks the board. If the build says the name is wrong, look inside the dts folders of the source tree for the exact file name of your version.
- `CROSS_COMPILE` is the compiler prefix from step 2.

Check the result:

```bash
ls -l u-boot.bin u-boot-nodtb.bin u-boot.dtb
```

Save the outputs in their own folder:

```bash
cp u-boot.bin u-boot-nodtb.bin u-boot.dtb $WORK/out/uboot/
ls -l $WORK/out/uboot/
```

The FIP uses two of these files: u-boot-nodtb.bin (U-Boot without a device tree) and u-boot.dtb (its device tree). u-boot.bin is both joined together. We keep it for reference.

## Step 5: Get SCP-firmware

OP-TEE needs SCP-firmware as its SCMI server (see the big picture). Use ST’s fork. The upstream SCP-firmware repositories do not contain the stm32mp2 port, so they do not work here.

```bash
cd $WORK/src
git clone --depth 1 --branch v2.16.0-stm32mp --recurse-submodules --shallow-submodules https://github.com/STMicroelectronics/SCP-firmware.git
ls SCP-firmware/product/optee/
```

You must see a folder called stm32mp2 in the list (next to common, fvp and stm32mp1). If it is missing, you cloned the wrong repository or branch.

There is nothing to build here. OP-TEE compiles the SCP-firmware code itself in the next step.

## Step 6: Build OP-TEE (BL32)

```bash
cd $WORK/src
git clone --depth 1 --branch 4.11.0 https://github.com/OP-TEE/optee_os
cd optee_os
ls core/arch/arm/dts | grep stm32mp257f-dk
```

You should see stm32mp257f-dk.dts. This is the board device tree that gets built into OP-TEE. Now build:

```bash
make -j$(nproc) CROSS_COMPILE64=aarch64-buildroot-linux-gnu- CROSS_COMPILE32=arm-none-eabi- ARCH=arm PLATFORM=stm32mp2 CFG_SCP_FIRMWARE=$WORK/src/SCP-firmware CFG_EMBED_DTB_SOURCE_FILE=stm32mp257f-dk.dts
```

What each part does:

- `PLATFORM=stm32mp2` selects the STM32MP2 port.
- `ARCH=arm` is the OP-TEE name for both 32-bit and 64-bit Arm. The platform decides it is 64-bit.
- `CROSS_COMPILE64` is the compiler for the OP-TEE core.
- `CROSS_COMPILE32` is the compiler for the 32-bit parts.
- `CFG_SCP_FIRMWARE` points to the SCP-firmware source from step 5.
- `CFG_EMBED_DTB_SOURCE_FILE` is the board device tree built into OP-TEE.

Do not add `CFG_SCMI_SCPFW=n` to make the SCP-firmware error go away. It builds, but the SCMI server is then missing and the board resets in a loop.

Check the result:

```bash
ls out/arm-plat-stm32mp2/core/ | grep tee
grep CFG_SCMI_SCPFW= out/arm-plat-stm32mp2/conf.mk
```

You should see tee-header_v2.bin and tee-pager_v2.bin, and the setting CFG_SCMI_SCPFW=y.

Save the outputs:

```bash
cp out/arm-plat-stm32mp2/core/tee-header_v2.bin out/arm-plat-stm32mp2/core/tee-pager_v2.bin $WORK/out/optee/
ls -l $WORK/out/optee/
```

tee-header_v2.bin is tiny (28 bytes) because it is only a header that describes the image. tee-pager_v2.bin is the real code (about 640 KB). The FIP needs both.

## Step 7: Prepare TF-A (BL2 and BL31)

TF-A needs three extra things before it can build: its source, two helper libraries (git submodules), and the DDR PHY firmware.

```bash
cd $WORK/src
git clone --depth 1 --branch v2.16.0 https://github.com/ARM-software/arm-trusted-firmware.git
cd arm-trusted-firmware
git submodule update --init --depth 1 contrib/dtc
git submodule update --init --depth 1 contrib/zlib
git clone --depth 1 https://github.com/STMicroelectronics/stm32-ddr-phy-binary.git drivers/st/ddr/phy/firmware/bin
```

Why the submodule commands? A git submodule is a repository nested inside another one. A shallow clone leaves those folders empty, and the build then fails with a message like No rule to make target contrib/dtc/libfdt/Makefile.libfdt or contrib/zlib/adler32.c. The two commands above fill them:

- `contrib/dtc` is libfdt, the device tree library.
- `contrib/zlib` is zlib, used to decompress some images.

The third clone downloads the DDR PHY training firmware from ST. Check it:

```bash
ls contrib/dtc/libfdt/Makefile.libfdt contrib/zlib/adler32.c
ls drivers/st/ddr/phy/firmware/bin/stm32mp2
```

The first command must print two paths. The second must list ddr3_pmu_train.bin, ddr4_pmu_train.bin and lpddr4_pmu_train.bin. The DK has LPDDR4 RAM, so the lpddr4 file is the one we use.

You can ignore the other submodules (mbed-tls, mcuboot and so on). They are only needed for signed boot or other boot modes.

## Step 8: Build BL2 and BL31 with TF-A

```bash
source ~/stm32mp2-boot/env.sh
cd $WORK/src/arm-trusted-firmware
make -j$(nproc) CROSS_COMPILE=aarch64-buildroot-linux-gnu- PLAT=stm32mp2 STM32MP_LPDDR4_TYPE=1 SPD=opteed DTB_FILE_NAME=stm32mp257f-dk.dtb STM32MP_SDMMC=1
```

What each flag does:

- `PLAT=stm32mp2` selects the STM32MP2 port.
- `STM32MP_LPDDR4_TYPE=1` compiles the LPDDR4 RAM driver. The DK uses LPDDR4. Other boards may use DDR3 or DDR4.
- `SPD=opteed` tells TF-A that the secure OS is OP-TEE.
- `DTB_FILE_NAME=stm32mp257f-dk.dtb` is the board device tree for BL2.
- `STM32MP_SDMMC=1` means BL2 reads the FIP from the SD card.

BL2 and BL31 come from this one build. Check the result:

```bash
ls build/stm32mp2/release/
```

You should see:

- `tf-a-stm32mp257f-dk.stm32`: BL2 with the STM32 header. The build prints Image Type: ST Microelectronics STM32 V2.2 for it. This file is what the ROM code loads.
- `bl31.bin`: the secure monitor.
- the `fdts` folder: device trees that go into the FIP.

## Step 9: Build the FIP

Now we pack U-Boot, OP-TEE, BL31 and the DDR firmware into fip.bin. Run this in the same TF-A folder:

```bash
make -j$(nproc) CROSS_COMPILE=aarch64-buildroot-linux-gnu- PLAT=stm32mp2 STM32MP_LPDDR4_TYPE=1 SPD=opteed DTB_FILE_NAME=stm32mp257f-dk.dtb STM32MP_SDMMC=1 BL33=$WORK/out/uboot/u-boot-nodtb.bin BL33_CFG=$WORK/out/uboot/u-boot.dtb BL32=$WORK/out/optee/tee-header_v2.bin BL32_EXTRA1=$WORK/out/optee/tee-pager_v2.bin fip
ls -l build/stm32mp2/release/fip.bin
```

The new flags:

- `BL33` and `BL33_CFG` are U-Boot and its device tree.
- `BL32` and `BL32_EXTRA1` are the OP-TEE header and the OP-TEE code.
- `fip` is the make target that builds the package.

The file must be smaller than 4 MiB (4194304 bytes), because the FIP partitions on our card are 4M. We do not use the Trusted Boot Board section of the TF-A docs. That is only for signed (authenticated) boot.

Save the two final files:

```bash
cp build/stm32mp2/release/tf-a-stm32mp257f-dk.stm32 build/stm32mp2/release/fip.bin $WORK/out/tfa/
ls -l $WORK/out/tfa/
```

All the building is done. You now have two files in out/tfa/, and they are the only ones that go to the SD card.

## Step 10: Look at the SD card and back it up

This is the dangerous part, because a wrong device name can wipe the wrong disk. Go slowly.

Plug the SD card in, then run:

```bash
lsblk -o NAME,SIZE,TYPE,PARTLABEL,MOUNTPOINTS
```

Find the disk by its size. For us it was `/dev/sda`, 14.8G. Your name may differ, and your system disks (for example nvme0n1) must never be touched. For a second check, run `sudo dmesg | tail` right after plugging the card in. It prints the name of the new disk.

We did not repartition the card. A card flashed with ST’s Starter Package already has this layout, and we only replace the contents of four partitions:

| Partition | Size | Label | Use |
|---|---|---|---|
| sda1 | 256K | fsbla1 | BL2, copy 1 |
| sda2 | 256K | fsbla2 | BL2, copy 2 |
| sda3 | 256K | metadata1 | Update state, copy 1 |
| sda4 | 256K | metadata2 | Update state, copy 2 |
| sda5 | 4M | fip-a | FIP, bank A |
| sda6 | 4M | fip-b | FIP, bank B |
| sda7 | 512K | u-boot-env | U-Boot saved environment |
| sda8 to sda11 | 64M, 250M, 4G, 495.5M | bootfs, vendorfs, rootfs, userfs | Linux system |

Why do some partitions come in pairs? ST’s layout supports safe firmware updates with an A bank and a B bank, and the metadata partitions say which bank is active.

Make a backup of the original ST boot partitions. This lets you go back to a working board at any time:

```bash
cd $WORK/out/sd-backup
for p in fsbla1 fsbla2 fip-a fip-b metadata1 metadata2 u-boot-env; do sudo dd if=/dev/disk/by-partlabel/$p of=$p.bin bs=64K status=none; done
ls -l
```

You should see seven .bin files. The paths in /dev/disk/by-partlabel/ use the label names, which is safer than typing sda1. Keep only this one SD card plugged in while you do this, so no other disk can share the same labels.

## Step 11: Flash the card

```bash
cd $WORK/out/tfa
sudo dd if=tf-a-stm32mp257f-dk.stm32 of=/dev/disk/by-partlabel/fsbla1 conv=fsync
sudo dd if=tf-a-stm32mp257f-dk.stm32 of=/dev/disk/by-partlabel/fsbla2 conv=fsync
sudo dd if=fip.bin of=/dev/disk/by-partlabel/fip-a conv=fsync
sudo dd if=fip.bin of=/dev/disk/by-partlabel/fip-b conv=fsync
sync
```

What this does:

- `dd if=FILE of=TARGET` copies raw bytes from the file to the target.
- `conv=fsync` makes dd wait until the data is really on the card.
- BL2 goes to both fsbla1 and fsbla2. The ROM code tries copy 1 and falls back to copy 2.
- The FIP goes to both fip-a and fip-b. We did not read the metadata partitions, so we do not know which bank is active. Writing both is safe.
- We do not touch metadata1, metadata2, u-boot-env, bootfs, vendorfs, rootfs and userfs.

When `sync` returns, remove the card safely.

## Step 12: Boot and watch the serial console

1. Put the card into the board.
2. Set the boot switches of the DK to SD card boot (see the board user manual for the switch positions).
3. Connect the ST-LINK USB port to your PC.
4. Open the console on your PC:

```bash
sudo picocom -b 115200 /dev/ttyACM0
```

5. Power on the board.

The port name /dev/ttyACM0 can differ. Run `sudo dmesg | tail` after plugging in the cable to see the real name. To leave picocom press Ctrl+A, then Ctrl+X.

A good boot looks like this (shortened):

```
NOTICE:  BL2: v2.16.0(release):v2.16.0
NOTICE:  BL2: Booting BL31
NOTICE:  BL31: v2.16.0(release):v2.16.0
I/TC: OP-TEE version: 4.11.0 ...
SCP-firmware v2.16.0-stm32mp-r1
[FWK] Module initialization complete!
I/TC: Primary CPU switching to normal world boot

U-Boot 2026.10 (Dec 11 2026 - 20:55:02 +0200)
...
DRAM:  4 GiB
...
STM32MP>
```

If you see the STM32MP> prompt, you did it. Our U-Boot is running on the board.

## Reading the boot log

Each line family tells you which stage is talking.

| Log line | Stage | Meaning |
|---|---|---|
| NOTICE: CPU, Model, Board, Reset reason | BL2 | BL2 found the chip and the board. Cold boot after power on. |
| NOTICE: BL2: v2.16.0 ... Booting BL31 | BL2 | BL2 loaded the FIP images and jumps to BL31. |
| NOTICE: BL31: v2.16.0 | BL31 | The secure monitor runs at EL3. |
| I/TC: ... OP-TEE version: 4.11.0 | BL32 | OP-TEE started. I/TC means info from the trusted core. |
| SCP-firmware v2.16.0-stm32mp-r1 ... Module initialization complete | BL32 | The SCMI server inside OP-TEE is ready. This line is missing in the failed boots. |
| I/TC: Primary CPU switching to normal world boot | BL32 to BL33 | OP-TEE is done and hands over to U-Boot. |
| U-Boot 2026.10 | BL33 | Our U-Boot runs. |
| DRAM: 4 GiB | BL33 | The RAM that BL2 trained is visible to U-Boot. |
| WDT: Started watchdog ... | BL33 | U-Boot feeds the watchdog, so the board no longer resets. |
| STM32MP> | BL33 | The U-Boot prompt. Goal reached. |

## Troubleshooting

These are the real problems we hit, in the order they appeared.

| Problem | Cause | Fix |
|---|---|---|
| OP-TEE stops with: CFG_SCMI_SCPFW=y requires CFG_SCP_FIRMWARE configuration | The STM32MP2 default needs the SCP-firmware source tree | Do step 5 and pass CFG_SCP_FIRMWARE in step 6 |
| OP-TEE was built with CFG_SCMI_SCPFW=n. The board resets in a loop with Panic Watchdog and error 0xffff000a | That flag removes the SCMI server. U-Boot asks OP-TEE for the SCMI service (UUID a8cfe406), OP-TEE answers not found, nobody feeds the watchdog, and OP-TEE panics | Never turn it off. Build with the real SCP-firmware |
| OP-TEE error: product/optee/stm32mp2/sub-stm32mp2.mk: No such file | The SCP-firmware on Arm’s GitHub has no stm32mp2 port. The main branch on Arm’s GitLab only keeps juno, morello and totalcompute. The upstream v2.16.0 tag only has stm32mp1 | Use ST’s fork, branch v2.16.0-stm32mp (step 5) |
| TF-A: No rule to make target contrib/dtc/libfdt/Makefile.libfdt | The submodule folder is empty after a shallow clone | git submodule update --init --depth 1 contrib/dtc |
| TF-A: No rule to make target contrib/zlib/adler32.c | Same problem for zlib | git submodule update --init --depth 1 contrib/zlib |
| No serial output at all | Wrong boot switches, wrong port name, or a bad cable | Check the switches for SD boot, run dmesg to find the port name, and try another cable |

A habit that helps: when make says a file is missing, ask where that file should come from (a submodule, another repository, another branch) before you change any flag.

## Warnings that remain (the board still boots)

These appear in our working log. None of them stops U-Boot. We have not fixed them yet.

- `PTA_BSEC invoke failed` and `sys_open_ta_bin(94cf71ad...)`: U-Boot asks OP-TEE for the BSEC service (it reads the chip fuses), and OP-TEE could not provide it. This is also why the CPU line shows `STM32MP25??XX Rev.?`. We think a BSEC option is not enabled in our OP-TEE build. The exact option name is not confirmed yet.
- `Failed to get monotonic counter for REE FS`: a secure storage warning. Normal when secure storage is not set up.
- `This OP-TEE configuration might be insecure`: normal for a development build.
- `Unknown command 'tftp'`, `FDT_ERR_BADMAGIC` and `Bad Linux ARM64 Image magic`: the saved U-Boot environment (partition u-boot-env) came from the ST image. It tries to boot a kernel over the network, which our U-Boot does not support. The boot chain is fine. We simply have no kernel and no boot script yet.

## Restore the original ST image

The backup from step 10 brings back the working ST firmware at any time:

```bash
cd ~/stm32mp2-boot/out/sd-backup
for p in fsbla1 fsbla2 fip-a fip-b; do sudo dd if=$p.bin of=/dev/disk/by-partlabel/$p conv=fsync; done
sync
```

## What we learned

- The ROM code loads only BL2. BL2 loads everything else from the FIP.
- BL2 and BL31 come from one TF-A build. OP-TEE and U-Boot are separate projects.
- Each stage has a job: BL2 starts the RAM, BL31 guards the secure world, OP-TEE runs secure services, U-Boot loads the operating system.
- Keep every build output in its own folder. Then the FIP step is just a list of file paths.
- A boot problem is easy to place if you read the log by stage.

Next in the series: boot Linux from this U-Boot.

## Symbols declaration

### Boot terms

| Symbol | Stands for | Short meaning |
|---|---|---|
| ROM code | Read-only memory code | The first code that runs. It is inside the chip and cannot change. |
| FSBL | First stage bootloader | Here it is TF-A BL2. It starts the RAM and loads the rest. |
| SSBL | Second stage bootloader | Here it is U-Boot. It loads the operating system. |
| BL2 | Boot loader stage 2 | TF-A first stage. Runs once. |
| BL31 | Boot loader stage 3.1 | The secure monitor that stays resident. |
| BL32 | Boot loader stage 3.2 | The secure OS, OP-TEE here. |
| BL33 | Boot loader stage 3.3 | The non-secure bootloader, U-Boot here. |
| TF-A | Trusted Firmware-A | Open source secure firmware for Arm Cortex-A. |
| OP-TEE | Open Portable Trusted Execution Environment | The secure OS that runs trusted applications. |
| U-Boot | Universal Boot Loader | The bootloader that loads Linux. |
| FIP | Firmware Image Package | One file that holds many boot images. |
| STM32 header | ST image header | A small header the ROM code needs before it accepts BL2. |
| SYSRAM | System RAM | Small fast internal memory where BL2 runs. |
| DDR | Double data rate RAM | The main external RAM. |
| LPDDR4 | Low power DDR4 | The type of RAM on the DK. |
| DDR PHY | DDR physical layer | The hardware link to the RAM. It needs training firmware. |
| A35 | Arm Cortex-A35 | The main application cores. |
| M33 | Arm Cortex-M33 | The small helper core. |
| EL0 to EL3 | Exception levels | Privilege levels. A higher number means more power. |
| S-EL1 | Secure EL1 | EL1 in the secure world. OP-TEE runs here. |
| Secure world | TrustZone secure side | The protected side for keys and secure services. |
| Non-secure world | TrustZone normal side | Where U-Boot and Linux run. |
| TA | Trusted application | A program that runs inside OP-TEE. |
| PTA | Pseudo trusted application | A service built into OP-TEE itself. |
| BSEC | Boot and security controller | The block that holds the chip fuses (OTP). |
| SCMI | System Control and Management Interface | A standard way to ask for clocks, resets and power. |
| SCP | System control processor | The role that manages clocks and power. SCP-firmware provides it as a library. |
| IWDG | Independent watchdog | A timer that resets the board if nobody feeds it. |
| UUID | Universally unique identifier | A long ID that names an image or a service. |
| MMU | Memory management unit | The hardware that maps memory addresses. |
| SD and MMC | Memory card interfaces | How the board reads the SD card. |

### Build and tool terms

| Symbol | Stands for | Short meaning |
|---|---|---|
| Cross compiler | A compiler for another CPU type | Runs on your PC and makes code for the board. |
| Toolchain | Compiler plus related tools | The full set that builds the code. |
| defconfig | Default configuration | A ready-made settings file for one board family. |
| Device tree (.dts, .dtb) | Hardware description | .dts is the source text and .dtb is the compiled file. |
| Shallow clone | A git clone with little history | Smaller and faster to download. |
| Submodule | A git repository inside another one | Must be filled with a separate command after a shallow clone. |
| Tarball (.tar.xz) | A compressed archive file | Unpack it with tar xf. |
| GPT | GUID partition table | The partition table type on the SD card. |

### Commands and flags

| Symbol | Meaning |
|---|---|
| `git clone --depth 1` | Download only the latest commit. |
| `--branch` | Choose a branch or a tag to download. |
| `--recurse-submodules` | Also download the repositories nested inside. |
| `--shallow-submodules` | Download those nested repositories with little history. |
| `git submodule update --init` | Download a nested repository that is still empty. |
| `make -j$(nproc)` | Build using all CPU cores. |
| `$(nproc)` | The number of CPU cores. |
| `CROSS_COMPILE` | Prefix of the compiler that builds for another CPU type. |
| `CROSS_COMPILE64` and `CROSS_COMPILE32` | The same, for the 64-bit and 32-bit parts of OP-TEE. |
| `PLAT` and `PLATFORM` | Which chip family to build for. |
| `ARCH=arm` | The OP-TEE name for the Arm family. |
| `SPD=opteed` | Tells TF-A that the secure OS is OP-TEE. |
| `STM32MP_LPDDR4_TYPE=1` | Build the LPDDR4 RAM driver. |
| `STM32MP_SDMMC=1` | Boot from the SD card. |
| `DTB_FILE_NAME` | The board device tree file. |
| `DEVICE_TREE` | The board name for the U-Boot build. |
| `BL33` and `BL33_CFG` | The U-Boot binary and its device tree, for the FIP. |
| `BL32` and `BL32_EXTRA1` | The OP-TEE header file and the OP-TEE code file, for the FIP. |
| `CFG_SCP_FIRMWARE` | Folder path of the SCP-firmware source. |
| `CFG_SCMI_SCPFW` | Switch for the SCMI server inside OP-TEE. |
| `CFG_EMBED_DTB_SOURCE_FILE` | The board device tree built into OP-TEE. |
| `dd if= of=` | Copy raw data. if is the input, of is the output target. |
| `conv=fsync` | Make dd wait until the data is on the card. |
| `sync` | Write all waiting data to the disks. |
| `/dev/disk/by-partlabel/NAME` | A safe path that finds a partition by its label. |
| `$WORK` | Our main folder, ~/stm32mp2-boot. |
| `$HOME` | Your home folder path. |
| `source env.sh` | Load the saved settings (WORK and PATH) into this terminal. |
| `export PATH=...` | Adds a folder to the command search path for this terminal. |
| `picocom` | A serial terminal program. |
| 115200 8N1 | Serial speed, 8 data bits, no parity, 1 stop bit. |
| → | Arrow in the diagrams. Means: then this stage runs next. |
| NOTICE, I/TC, E/TC | Log prefixes. Notice from TF-A, info from the OP-TEE core, error from the OP-TEE core. |
| STM32MP> | The U-Boot prompt. It waits for your commands. |