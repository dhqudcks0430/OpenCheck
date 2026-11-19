// EXP-0017 H index (EGV spec amendment "blind cross-file navigation pilot", 암 계약). Placeholders __X__ filled by graph_index.py.
// SOURCES: every call inside an application method whose receiver chain is rooted at the identifier `request`
// (request.args.get(...), request.get_json(...), ...). SINKS: first positional argument of calls named in the generic
// catalog __CATALOG__. One reachableByFlows over all pairs; each flow is printed as its ordered CFG elements.
import io.shiftleft.codepropertygraph.generated.nodes._

def esc(s: String): String = {
  val sb = new StringBuilder
  s.foreach {
    case '"' => sb.append("\\\""); case '\\' => sb.append("\\\\"); case '\n' => sb.append("\\n")
    case '\r' => sb.append("\\r"); case '\t' => sb.append("\\t")
    case c if c < ' ' => sb.append(f"\\u${c.toInt}%04x")
    case c => sb.append(c)
  }
  sb.toString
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
def lineOf(n: CfgNode): Int = n.lineNumber.map(_.toInt).getOrElse(-1)

importCpg(__CPG__)
val catalog: Set[String] = Set(__CATALOG__)
val appMethods = cpg.method.filterNot(_.isExternal).filter(m => m.filename != null && m.filename.endsWith(".py")).l
val srcs = appMethods.flatMap(_.ast.isCall.l).filter(c => !c.name.startsWith("<") && base(c).exists(rootedAtRequest)).distinct
val sinkCalls = cpg.call.filter(c => catalog.contains(c.name)).filter(c => c.method.filename != null && c.method.filename.endsWith(".py")).l
val sinkArgs = sinkCalls.flatMap(_.argument.l.filter(_.argumentIndex == 1))
println("__PREFIX__{\"n_src\":" + srcs.size + ",\"n_sink\":" + sinkCalls.size + "}")
val flows = if (srcs.isEmpty || sinkArgs.isEmpty) Nil else sinkArgs.reachableByFlows(srcs.iterator).l
flows.foreach { p =>
  val els = p.elements.collect { case n: CfgNode => n }
  val last = els.last
  val sc = sinkCalls.find(c => c.argument.l.exists(_.id == last.id))
  val steps = els.map(n => s"""{"file":${q(n.method.filename)},"method":${q(n.method.name)},"mline":${n.method.lineNumber.map(_.toInt).getOrElse(-1)},"line":${lineOf(n)}}""").mkString(",")
  val sinkJ = sc.map(c => s"""{"file":${q(c.method.filename)},"method":${q(c.method.name)},"line":${lineOf(c)},"name":${q(c.name)},"code":${q(c.code.take(160))}}""").getOrElse("null")
  println(s"""__PREFIX__{"sink":$sinkJ,"steps":[$steps]}""")
}
println("__PREFIX__{\"done\":true,\"n_flows\":" + flows.size + "}")
