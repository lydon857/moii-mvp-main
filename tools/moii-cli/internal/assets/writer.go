package assets

import (
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
)

// WriteResult 描述一次部署文件写出结果。
type WriteResult struct {
	Written []string // 新写入的相对路径
	Skipped []string // 已存在跳过的相对路径
}

// WriteDeployFiles 把内嵌 files/ 下的全部文件写到 root 下，缺啥补啥。
// 已存在的文件不覆盖（用户可能已自定义 nginx/sandbox 配置）。
// 返回写入和跳过列表，方便上层打印日志。
func WriteDeployFiles(root string) (*WriteResult, error) {
	res := &WriteResult{}
	root = filepath.Clean(root)

	err := fs.WalkDir(DeployFiles, "files", func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		// 去掉顶层 "files/" 前缀
		rel := strings.TrimPrefix(p, "files")
		rel = strings.TrimPrefix(rel, "/")
		if rel == "" {
			return nil
		}
		dst := filepath.Join(root, filepath.FromSlash(rel))

		if d.IsDir() {
			return os.MkdirAll(dst, 0o755)
		}

		// 已存在不覆盖
		if _, statErr := os.Stat(dst); statErr == nil {
			res.Skipped = append(res.Skipped, rel)
			return nil
		}

		data, err := DeployFiles.ReadFile(p)
		if err != nil {
			return fmt.Errorf("读取内嵌 %s: %w", p, err)
		}
		if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
			return fmt.Errorf("建目录 %s: %w", filepath.Dir(dst), err)
		}
		mode := os.FileMode(0o644)
		// 保留 .sh 可执行
		if strings.HasSuffix(rel, ".sh") {
			mode = 0o755
		}
		if err := os.WriteFile(dst, data, mode); err != nil {
			return fmt.Errorf("写出 %s: %w", dst, err)
		}
		res.Written = append(res.Written, rel)
		return nil
	})
	if err != nil {
		return res, err
	}
	return res, nil
}
