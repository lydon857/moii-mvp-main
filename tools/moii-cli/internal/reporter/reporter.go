// Package reporter 心跳上报客户端（stub —— 平台侧未上线，先打日志，接口稳定后改 HTTP POST）。
package reporter

import (
	"encoding/json"
	"fmt"
	"os"
	"runtime"
	"time"
)

// Heartbeat 上报字段（先打 JSON 到日志，未来 POST 到中央）。
type Heartbeat struct {
	StoreID    string            `json:"store_id"`
	Hostname   string            `json:"hostname"`
	OS         string            `json:"os"`
	Arch       string            `json:"arch"`
	CLIVersion string            `json:"cli_version"`
	Time       time.Time         `json:"time"`
	Containers []ContainerStatus `json:"containers"`
	LastUpdate *time.Time        `json:"last_update,omitempty"`
	Notes      string            `json:"notes,omitempty"`
}

type ContainerStatus struct {
	Service string `json:"service"`
	State   string `json:"state"`
	Status  string `json:"status"`
	Image   string `json:"image,omitempty"`
}

// Send 现阶段：写本地 jsonl 日志。后续 PostURL 非空则 POST 到中央。
func Send(hb Heartbeat, postURL string) error {
	hb.Time = time.Now().UTC()
	if hb.OS == "" {
		hb.OS = runtime.GOOS
	}
	if hb.Arch == "" {
		hb.Arch = runtime.GOARCH
	}
	host, _ := os.Hostname()
	if hb.Hostname == "" {
		hb.Hostname = host
	}

	data, err := json.Marshal(hb)
	if err != nil {
		return err
	}

	// 平台侧 stub：先 stderr 打 JSON，将来改成 HTTP POST
	fmt.Fprintln(os.Stderr, string(data))

	if postURL != "" {
		// TODO: HTTP POST 到 platform，加重试 + 超时 + token
		_ = postURL
	}
	return nil
}
