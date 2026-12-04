// pack builds the Linux packages of build.sh reproducibly (fixed times and owners):
//
//	pack deb    -bin <hivefirm-kasa> -version <v> -files <packaging/linux> -out <file.deb>
//	pack appdir -bin <hivefirm-kasa> -files <packaging/linux> -out <AppDir>
package main

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"flag"
	"fmt"
	"image"
	"image/color"
	"image/png"
	"os"
	"path/filepath"
	"strings"
	"time"
)

var epoch = time.Unix(0, 0)

type entry struct {
	name string
	mode int64
	data []byte
}

func read(path string) []byte {
	data, err := os.ReadFile(path)
	if err != nil {
		fail(err)
	}
	return data
}

func fail(err error) {
	fmt.Fprintln(os.Stderr, "pack:", err)
	os.Exit(1)
}

func tgz(entries []entry) []byte {
	var buf bytes.Buffer
	gz, _ := gzip.NewWriterLevel(&buf, gzip.BestCompression)
	gz.ModTime = epoch
	tw := tar.NewWriter(gz)
	dirs := map[string]bool{}
	for _, e := range entries {
		parts := strings.Split(e.name, "/")
		for i := 1; i < len(parts); i++ {
			dir := strings.Join(parts[:i], "/") + "/"
			if !dirs[dir] {
				dirs[dir] = true
				tw.WriteHeader(&tar.Header{Typeflag: tar.TypeDir, Name: "./" + dir, Mode: 0o755, ModTime: epoch, Uname: "root", Gname: "root", Format: tar.FormatGNU})
			}
		}
		tw.WriteHeader(&tar.Header{Typeflag: tar.TypeReg, Name: "./" + e.name, Mode: e.mode, Size: int64(len(e.data)), ModTime: epoch, Uname: "root", Gname: "root", Format: tar.FormatGNU})
		tw.Write(e.data)
	}
	tw.Close()
	gz.Close()
	return buf.Bytes()
}

func arMember(buf *bytes.Buffer, name string, data []byte) {
	fmt.Fprintf(buf, "%-16s%-12d%-6d%-6d%-8o%-10d`\n", name, 0, 0, 0, 0o100644, len(data))
	buf.Write(data)
	if len(data)%2 == 1 {
		buf.WriteByte('\n')
	}
}

func deb(bin, version, files, out string) {
	program := read(bin)
	control := fmt.Sprintf(`Package: hivefirm-kasa
Version: %s
Architecture: amd64
Maintainer: HiveFirm contributors <noreply@hivefirm.invalid>
Installed-Size: %d
Section: misc
Priority: optional
Recommends: network-manager
Description: HiveFirm Kasa — програма каси
 Локальна програма робочого місця касира HiveFirm: апаратний РРО MG N707TS
 (протокол «Хелп Мікро», автопошук, Digest), COM-сканери, журнал дій каси.
`, version, (len(program)+1023)/1024)
	ctl := tgz([]entry{
		{"control", 0o644, []byte(control)},
		{"postinst", 0o755, read(filepath.Join(files, "postinst"))},
		{"prerm", 0o755, read(filepath.Join(files, "prerm"))},
	})
	data := tgz([]entry{
		{"usr/bin/hivefirm-kasa", 0o755, program},
		{"usr/lib/systemd/user/hivefirm-kasa.service", 0o644, read(filepath.Join(files, "hivefirm-kasa.service"))},
	})
	var buf bytes.Buffer
	buf.WriteString("!<arch>\n")
	arMember(&buf, "debian-binary", []byte("2.0\n"))
	arMember(&buf, "control.tar.gz", ctl)
	arMember(&buf, "data.tar.gz", data)
	if err := os.WriteFile(out, buf.Bytes(), 0o644); err != nil {
		fail(err)
	}
}

// icon is a plain 64×64 icon of the AppImage (honey colour, a darker frame).
func icon() []byte {
	img := image.NewRGBA(image.Rect(0, 0, 64, 64))
	for y := 0; y < 64; y++ {
		for x := 0; x < 64; x++ {
			c := color.RGBA{0xF2, 0xA9, 0x00, 0xFF}
			if x < 4 || y < 4 || x > 59 || y > 59 {
				c = color.RGBA{0x8A, 0x5A, 0x00, 0xFF}
			}
			img.Set(x, y, c)
		}
	}
	var buf bytes.Buffer
	png.Encode(&buf, img)
	return buf.Bytes()
}

func appdir(bin, files, out string) {
	os.RemoveAll(out)
	write := func(name string, mode os.FileMode, data []byte) {
		path := filepath.Join(out, name)
		if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
			fail(err)
		}
		if err := os.WriteFile(path, data, mode); err != nil {
			fail(err)
		}
		os.Chmod(path, mode)
	}
	write("AppRun", 0o755, read(filepath.Join(files, "AppRun")))
	write("hivefirm-kasa.desktop", 0o644, read(filepath.Join(files, "hivefirm-kasa.desktop")))
	write("hivefirm-kasa.png", 0o644, icon())
	write("usr/bin/hivefirm-kasa", 0o755, read(bin))
}

func main() {
	if len(os.Args) < 2 {
		fail(fmt.Errorf("usage: pack deb|appdir …"))
	}
	fs := flag.NewFlagSet(os.Args[1], flag.ExitOnError)
	bin := fs.String("bin", "", "program binary")
	version := fs.String("version", "", "version")
	files := fs.String("files", "packaging/linux", "packaging files")
	out := fs.String("out", "", "output")
	fs.Parse(os.Args[2:])
	switch os.Args[1] {
	case "deb":
		deb(*bin, *version, *files, *out)
	case "appdir":
		appdir(*bin, *files, *out)
	default:
		fail(fmt.Errorf("unknown command %s", os.Args[1]))
	}
}
