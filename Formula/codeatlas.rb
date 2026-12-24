class Codeatlas < Formula
  desc "Investigate Python failures and query local code graphs"
  homepage "https://github.com/AryanSaini26/CodeAtlas"
  license "MIT"
  head "https://github.com/AryanSaini26/CodeAtlas.git", branch: "main"

  depends_on "python@3.12"

  def install
    python = Formula["python@3.12"].opt_bin/"python3.12"
    system python, "-m", "venv", libexec
    system libexec/"bin/python", "-m", "pip", "install", "--disable-pip-version-check", ".[mcp]"
    bin.install_symlink libexec/"bin/codeatlas", libexec/"bin/stratum"
  end

  test do
    assert_match "investigate", shell_output("#{bin}/stratum investigate --help")
    assert_match "codeatlas", shell_output("#{bin}/codeatlas --version")
  end
end
