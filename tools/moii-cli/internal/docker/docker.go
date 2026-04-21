// Package docker 包装 docker / docker compose CLI 调用。
package docker

import (
	"bytes"
	"fmt"
	"os"
	"os/exec"
	"strings"
)

// Services 是店端需要管理的容器清单。
// 备选向量库（qdrant/pgvector/chroma 等）在 compose 里有 profiles: 标签，默认不启，不列入。
var Services = []string{
	// Dify 存储权限初始化（一次性 busybox）
	"init_permissions",

	// v9 核心 (7)
	"api-server-billing",
	"api-server-maintenance",
	"api-server-menu",
	"api-server-memory",
	"api-server-user",
	"langgraph-moii",
	"langgraph-bot8p",

	// Dify 全家桶 (11)
	"api",
	"web",
	"worker",
	"worker_beat",
	"nginx",
	"db_postgres",
	"redis",
	"sandbox",
	"plugin_daemon",
	"ssrf_proxy",
	"weaviate",

	// Langfuse 观测性 (7)
	"langfuse",
	"langfuse-db",
	"langfuse-clickhouse",
	"langfuse-redis",
	"langfuse-minio",
	"langfuse-minio-init",
	"langfuse-worker",
}

// CheckInstalled 检查 docker / docker compose v2 可用。
func CheckInstalled() error {
	if _, err := exec.LookPath("docker"); err != nil {
		return fmt.Errorf("docker 未安装")
	}
	cmd := exec.Command("docker", "compose", "version", "--short")
	if err := cmd.Run(); err != nil {
		return fmt.Errorf("docker compose v2 不可用")
	}
	return nil
}

// Login 调用 docker login（密码从 stdin 读，需调用方处理 tty 提示）。
func Login(registry, username string) error {
	cmd := exec.Command("docker", "login", "--username="+username, registry)
	cmd.Stdin = os.Stdin
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	return cmd.Run()
}

// IsLoggedIn 启发式判断是否已登录（docker info 里能看到 Username）。
func IsLoggedIn(username string) bool {
	cmd := exec.Command("docker", "info")
	out, err := cmd.Output()
	if err != nil {
		return false
	}
	return strings.Contains(string(out), "Username: "+username)
}

// LocalDigest 返回本地镜像的 RepoDigest（不存在时返回空串）。
func LocalDigest(image string) string {
	cmd := exec.Command("docker", "image", "inspect", image, "--format", "{{index .RepoDigests 0}}")
	out, err := cmd.Output()
	if err != nil {
		return ""
	}
	parts := strings.SplitN(strings.TrimSpace(string(out)), "@", 2)
	if len(parts) != 2 {
		return ""
	}
	return parts[1]
}

// RemoteDigest 通过 docker manifest inspect 拿远端 digest。
func RemoteDigest(image string) (string, error) {
	cmd := exec.Command("docker", "manifest", "inspect", image)
	out, err := cmd.Output()
	if err != nil {
		return "", fmt.Errorf("manifest inspect %s: %w", image, err)
	}
	// 简单字符串扫描，不引入 json 解析（manifest 格式可能是 v1/v2/index）
	idx := bytes.Index(out, []byte(`"digest":"sha256:`))
	if idx < 0 {
		return "", fmt.Errorf("no digest in manifest for %s", image)
	}
	rest := out[idx+len(`"digest":"`):]
	end := bytes.IndexByte(rest, '"')
	if end < 0 {
		return "", fmt.Errorf("malformed manifest for %s", image)
	}
	return string(rest[:end]), nil
}

// composeBaseArgs 显式传 -f / --env-file，确保不依赖 CWD。
func composeBaseArgs(composeFile, envFile string) []string {
	args := []string{"compose"}
	if composeFile != "" {
		args = append(args, "-f", composeFile)
	}
	if envFile != "" {
		args = append(args, "--env-file", envFile)
	}
	return args
}

// ComposePull 调用 docker compose pull。
func ComposePull(composeFile, envFile string, services []string) error {
	args := append(composeBaseArgs(composeFile, envFile), "pull")
	args = append(args, services...)
	return runForeground("docker", args...)
}

// ComposeUp 调用 docker compose up -d。
func ComposeUp(composeFile, envFile string, services []string) error {
	args := append(composeBaseArgs(composeFile, envFile), "up", "-d")
	args = append(args, services...)
	return runForeground("docker", args...)
}

// ComposePS 返回 ps --format 解析的服务状态列表。
type ServiceState struct {
	Service string
	State   string
	Status  string
}

func ComposePS(composeFile, envFile string) ([]ServiceState, error) {
	args := append(composeBaseArgs(composeFile, envFile), "ps",
		"--format", "{{.Service}}|{{.State}}|{{.Status}}")
	cmd := exec.Command("docker", args...)
	out, err := cmd.Output()
	if err != nil {
		return nil, err
	}
	var states []ServiceState
	for _, line := range strings.Split(strings.TrimSpace(string(out)), "\n") {
		if line == "" {
			continue
		}
		parts := strings.SplitN(line, "|", 3)
		if len(parts) != 3 {
			continue
		}
		states = append(states, ServiceState{Service: parts[0], State: parts[1], Status: parts[2]})
	}
	return states, nil
}

func runForeground(name string, args ...string) error {
	cmd := exec.Command(name, args...)
	cmd.Stdout = os.Stdout
	cmd.Stderr = os.Stderr
	cmd.Stdin = os.Stdin
	return cmd.Run()
}
