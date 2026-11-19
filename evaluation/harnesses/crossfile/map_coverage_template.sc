// EXP-0018 E1 map coverage (pull-context spec §5 L1, §10 E1). Placeholders __X__ filled by map_coverage.py.
// Entry methods: W1 (holds a call rooted at identifier `request`), C1 (holds a CLI/env read), W2 (decorated entry
// functions, from Python AST: exact (file, name)), G1 (GUI callbacks, from Python AST: by name). BFS over resolved
// application call edges up to depth __MAXD__; prints every reached method with its minimal distance.
import io.shiftleft.codepropertygraph.generated.nodes._

def esc(s: String): String = s.flatMap {
  case '"' => "\\\""; case '\\' => "\\\\"; case '\n' => "\\n"; case '\r' => "\\r"; case '\t' => "\\t"
  case c if c < ' ' => f"\\u${c.toInt}%04x"; case c => c.toString
}
def q(s: String): String = "\"" + esc(s) + "\""
def base(c: Call): Option[Expression] =
  if (c.name == "<operator>.fieldAccess" || c.name == "<operator>.indexAccess") c.argument.argumentIndex(1).headOption
  else if (c.name.startsWith("<")) None
  else c.argument.argumentIndex(0).headOption
@annotation.tailrec
def rootedAtRequest(e: Expression): Boolean = e match {
  case i: Identifier => i.name == "request"
  case c: Call => base(c) match { case Some(b) => rootedAtRequest(b); case None => false }
  case _ => false
}

importCpg(__CPG__)
val root = __ROOT__
def rel(f: String): String = if (f == null) "" else if (f.startsWith(root + "/")) f.substring(root.length + 1) else f.stripPrefix("./")
val w2: Set[(String, String)] = Set(__W2__)
val g1: Set[String] = Set(__G1__)
val cliNames = Set("parse_args", "parse_known_args", "getenv", "input")

val appMethods = cpg.method.filterNot(_.isExternal).filter(m => m.filename != null && m.filename.endsWith(".py")).l
def holds(m: Method, p: Call => Boolean): Boolean = m.ast.isCall.l.exists(c => c.method == m && p(c))
val entry = appMethods.filter { m =>
  w2.contains((rel(m.filename), m.name)) || g1.contains(m.name) ||
  holds(m, c => !c.name.startsWith("<") && base(c).exists(rootedAtRequest)) ||
  holds(m, c => cliNames.contains(c.name) || c.code.matches("^(sys\\.argv|os\\.environ)([\\[.(].*)?$"))
}
println("__PREFIX__" + s"""{"n_methods":${appMethods.size},"n_entry":${entry.size}}""")
var dist = scala.collection.mutable.Map[Long, Int]()
entry.foreach(m => dist(m.id) = 0)
var frontier: List[Method] = entry
var d = 0
while (frontier.nonEmpty && d < __MAXD__) {
  d += 1
  val next = frontier.flatMap(_.call.callee.filterNot(_.isExternal).l).distinct.filterNot(m => dist.contains(m.id))
  next.foreach(m => dist(m.id) = d)
  frontier = next
}
appMethods.filter(m => dist.contains(m.id)).foreach { m =>
  println("__PREFIX__" + s"""{"file":${q(rel(m.filename))},"method":${q(m.name)},"dist":${dist(m.id)}}""")
}
println("__PREFIX__{\"done\":true}")
