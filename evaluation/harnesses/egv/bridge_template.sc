// D3 graph-bridged discovery (EGV amendment 2026-11-16) — detection + token-free candidate enumeration.
// Emits qualified identities (so downstream edges/queries do not alias by short name):
//   SITE\t<file>\t<line>\t<enclosingName>\t<enclosingFullName>\t<code>
//   CAND\t<file>\t<line>\t<name>\t<fullName>\t<candFile>   (one line per candidate)
//   DONE                                                    (completion marker — absence ⇒ query failure)
// Candidate set is STRUCTURAL (no target tokens, 일반화-2): top-level functions defined in files under the
// same package directory as the site. KNOWN LIMITATION: receiver object-method dispatch, subpackage
// targets, dict/registry routing and operator.attrgetter are NOT modelled here (the LLM step then returns
// set_determinable=false when the real targets are not in this candidate set — e.g. a module whose registry lives elsewhere).
importCpg(__CPG__)

def pkgDir(fn: String): String = { val i = fn.lastIndexOf('/'); if (i < 0) "" else fn.substring(0, i) }

val topMethods = cpg.method.filterNot(_.name.startsWith("<")).l
    .filter(m => m.filename != null && m.filename.nonEmpty)

// getattr(recv, X) where X (2nd positional arg) is NOT a string literal → computed/reflective attribute access
val sites = cpg.call.name("getattr").l.filter { c =>
  c.argument.argumentIndex(2).headOption.exists(n => n.label != "LITERAL")
}

for (c <- sites) {
  val fn = c.location.filename
  val line = c.lineNumber.map(_.toString).getOrElse("-1")
  val encl = c.method.name
  val enclFull = c.method.fullName
  val code = c.code.replace("\t", " ").replace("\n", " ").take(200)
  println(s"SITE\t$fn\t$line\t$encl\t$enclFull\t$code")
  val dir = pkgDir(fn)
  val cands = topMethods.filter(m => pkgDir(m.filename) == dir && m.fullName != enclFull)
  for (m <- cands) println(s"CAND\t$fn\t$line\t${m.name}\t${m.fullName}\t${m.filename}")
}
println(s"NSITES\t${sites.size}")
println("DONE")
