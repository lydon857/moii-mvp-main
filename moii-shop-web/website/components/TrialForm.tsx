"use client";

import { useState } from "react";
import { TRIAL_FORM } from "@/lib/constants";

type FormState = "idle" | "loading" | "success" | "error";

export function TrialForm() {
  const [state, setState] = useState<FormState>("idle");
  const [errorMsg, setErrorMsg] = useState<string>("");
  const [formData, setFormData] = useState({
    name: "",
    shop_name: "",
    phone: "",
    city: "",
    note: "",
  });

  const handleChange = (
    e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>
  ) => {
    const { name, value } = e.target;
    setFormData((prev) => ({
      ...prev,
      [name]: value,
    }));
  };

  const handleSubmit = async (e: React.FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    setState("loading");
    setErrorMsg("");

    try {
      const response = await fetch("/api/submit-trial", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify(formData),
      });

      const result = await response.json();

      if (response.ok && result.success) {
        setState("success");
        setFormData({
          name: "",
          shop_name: "",
          phone: "",
          city: "",
          note: "",
        });
        // 3 秒后重置状态
        setTimeout(() => setState("idle"), 3000);
      } else {
        setState("error");
        setErrorMsg(result.error || TRIAL_FORM.errorMessage);
      }
    } catch (error) {
      setState("error");
      setErrorMsg(TRIAL_FORM.errorMessage);
      console.error("Form submission error:", error);
    }
  };

  if (state === "success") {
    return (
      <div className="max-w-md mx-auto text-center py-12">
        <div className="text-5xl mb-6">✨</div>
        <p className="text-lg text-cyan mb-4">{TRIAL_FORM.successMessage}</p>
        <p className="text-sm text-dim">
          我们会尽快与您联系，请保持电话畅通。
        </p>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} className="max-w-md mx-auto space-y-4">
      {TRIAL_FORM.fields.map((field) => (
        <div key={field.name}>
          <label
            htmlFor={field.name}
            className="block text-sm font-medium mb-2"
          >
            {field.label}
            {field.required && <span className="text-red">*</span>}
          </label>

          {field.type === "textarea" ? (
            <textarea
              id={field.name}
              name={field.name}
              placeholder={field.placeholder}
              value={formData[field.name as keyof typeof formData]}
              onChange={handleChange}
              rows={4}
              className="input-field resize-none"
              required={field.required}
            />
          ) : (
            <input
              id={field.name}
              type={field.type}
              name={field.name}
              placeholder={field.placeholder}
              value={formData[field.name as keyof typeof formData]}
              onChange={handleChange}
              className="input-field"
              required={field.required}
            />
          )}
        </div>
      ))}

      {state === "error" && (
        <div className="p-3 rounded-lg bg-red/[0.1] border border-red/[0.3] text-sm text-red">
          {errorMsg}
        </div>
      )}

      <button
        type="submit"
        disabled={state === "loading"}
        className="btn-primary w-full"
      >
        {state === "loading" ? (
          <>
            <span className="inline-block animate-spin">⌛</span>
            提交中...
          </>
        ) : (
          TRIAL_FORM.submitText
        )}
      </button>

      <p className="text-xs text-faint text-center">
        我们尊重您的隐私。您的信息仅用于产品演示和支持。
      </p>
    </form>
  );
}
