//go:build linux

package service

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

const systemdUnitDir = "/etc/systemd/system"

// Install 写入 systemd unit 文件并 enable + start。需 root。
func Install(s Spec) error {
	if os.Geteuid() != 0 {
		return fmt.Errorf("需要 root 权限注册 systemd 服务（请用 sudo）")
	}
	if err := os.MkdirAll(filepath.Dir(s.LogFile), 0o755); err != nil {
		return fmt.Errorf("create log dir: %w", err)
	}
	unitPath := filepath.Join(systemdUnitDir, s.Name+".service")
	unit := fmt.Sprintf(`[Unit]
Description=%s
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory=%s
ExecStart=%s %s
Restart=on-failure
RestartSec=10s
StandardOutput=append:%s
StandardError=append:%s

[Install]
WantedBy=multi-user.target
`, s.Description, s.WorkDir, s.ExecPath, strings.Join(s.Args, " "), s.LogFile, s.LogFile)

	if err := os.WriteFile(unitPath, []byte(unit), 0o644); err != nil {
		return fmt.Errorf("write unit: %w", err)
	}
	if err := run("systemctl", "daemon-reload"); err != nil {
		return err
	}
	if err := run("systemctl", "enable", s.Name+".service"); err != nil {
		return err
	}
	return run("systemctl", "restart", s.Name+".service")
}

func Uninstall(name string) error {
	if os.Geteuid() != 0 {
		return fmt.Errorf("需要 root 权限")
	}
	_ = run("systemctl", "stop", name+".service")
	_ = run("systemctl", "disable", name+".service")
	unitPath := filepath.Join(systemdUnitDir, name+".service")
	_ = os.Remove(unitPath)
	return run("systemctl", "daemon-reload")
}

func Status(name string) (string, error) {
	out, err := exec.Command("systemctl", "is-active", name+".service").CombinedOutput()
	return strings.TrimSpace(string(out)), err
}

func run(name string, args ...string) error {
	cmd := exec.Command(name, args...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	return cmd.Run()
}
