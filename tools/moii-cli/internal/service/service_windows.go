//go:build windows

package service

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// Install 用 schtasks 注册 Windows Scheduled Task（开机自启 + 失败重试）。
//
// 注：纯 Scheduled Task 比 Windows Service 简单（不需要 SCM 集成代码），
// 也能满足开机自启 + 长驻需求。需要管理员权限。
func Install(s Spec) error {
	if err := os.MkdirAll(filepath.Dir(s.LogFile), 0o755); err != nil {
		return fmt.Errorf("create log dir: %w", err)
	}

	// 构造命令行：cmd /c "<exe> <args> >> <logfile> 2>&1"
	var cmdLine strings.Builder
	cmdLine.WriteString(`"`)
	cmdLine.WriteString(s.ExecPath)
	cmdLine.WriteString(`"`)
	for _, a := range s.Args {
		cmdLine.WriteString(" ")
		cmdLine.WriteString(a)
	}
	cmdLine.WriteString(" >> ")
	cmdLine.WriteString(`"` + s.LogFile + `"`)
	cmdLine.WriteString(" 2>&1")

	// /SC ONSTART = 开机自启； /RL HIGHEST = 提权； /F = 强制覆盖已有任务
	args := []string{
		"/Create",
		"/TN", s.Name,
		"/SC", "ONSTART",
		"/RL", "HIGHEST",
		"/RU", "SYSTEM",
		"/TR", `cmd /c ` + cmdLine.String(),
		"/F",
	}
	if err := run("schtasks", args...); err != nil {
		return fmt.Errorf("schtasks /Create: %w", err)
	}
	// 立即跑一次
	return run("schtasks", "/Run", "/TN", s.Name)
}

func Uninstall(name string) error {
	_ = run("schtasks", "/End", "/TN", name)
	return run("schtasks", "/Delete", "/TN", name, "/F")
}

func Status(name string) (string, error) {
	out, err := exec.Command("schtasks", "/Query", "/TN", name).CombinedOutput()
	return strings.TrimSpace(string(out)), err
}

func run(name string, args ...string) error {
	cmd := exec.Command(name, args...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	return cmd.Run()
}
