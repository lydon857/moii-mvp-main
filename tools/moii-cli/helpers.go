package main

import (
	"bufio"
	"fmt"
	"os"
	"strings"
	"time"
)

// promptVar 在终端提示用户输入一个变量值，回车确认。
// hint 是变量用途说明（一行内）；example 是示例值，回车直接采用 example。
// 不接受空值（除非 example 非空）；EOF 时直接退出（避免 service/non-tty 环境无限循环）。
func promptVar(key, hint, example string) string {
	reader := bufio.NewReader(os.Stdin)
	for {
		fmt.Printf("\n  请输入 %s\n", key)
		if hint != "" {
			fmt.Printf("    用途: %s\n", hint)
		}
		if example != "" {
			fmt.Printf("    示例: %s（直接回车采用此值）\n", example)
		}
		fmt.Print("  > ")
		line, err := reader.ReadString('\n')
		if err != nil {
			fmt.Fprintln(os.Stderr, "\n❌ 读取输入失败（非交互终端？）：", err)
			os.Exit(2)
		}
		v := strings.TrimSpace(line)
		if v == "" && example != "" {
			return example
		}
		if v != "" {
			return v
		}
		fmt.Fprintln(os.Stderr, "  ⚠️  不能为空，请重新输入")
	}
}

func header(title, site string) {
	fmt.Println()
	fmt.Println("========================================")
	fmt.Println(" " + title)
	if site != "" {
		fmt.Println(" 场地: " + site)
	}
	fmt.Println(" 时间: " + time.Now().Format("2006-01-02 15:04:05"))
	fmt.Println("========================================")
	fmt.Println()
}

func footer(title, _ string) {
	fmt.Println()
	fmt.Println("========================================")
	fmt.Println(" ✅ " + title)
	fmt.Println("========================================")
	fmt.Println()
}

func step(tag, msg string) {
	fmt.Println(tag + " " + msg)
}

func ok(msg string) {
	fmt.Println("  ✅ " + msg)
}

func warn(msg string) {
	fmt.Fprintln(os.Stderr, "  ⚠️  "+msg)
}

func must(err error, what string) {
	if err == nil {
		return
	}
	fmt.Fprintf(os.Stderr, "❌ %s 失败: %v\n", what, err)
	os.Exit(1)
}

func mustFile(path, what string) {
	if _, err := os.Stat(path); err != nil {
		fmt.Fprintf(os.Stderr, "❌ %s 不存在: %s\n", what, path)
		os.Exit(1)
	}
}

func errExit(err error) {
	fmt.Fprintln(os.Stderr, "❌", err)
	os.Exit(1)
}

func splitHost(registry string) string {
	if i := strings.IndexByte(registry, '/'); i > 0 {
		return registry[:i]
	}
	return registry
}

func redact(v string) string {
	if len(v) <= 8 {
		return strings.Repeat("*", len(v))
	}
	return v[:8] + "..."
}
