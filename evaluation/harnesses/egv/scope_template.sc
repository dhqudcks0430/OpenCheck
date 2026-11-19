// EGV discovery-supplement scope enumeration (D1 "graph_scope"); placeholders __X__ are filled by scope.build_script.
// A SCOPE FUNCTION is a method of an included file (not "<module>", not synthetic) containing at least one external call
// (no resolved non-external callee, as in witness_template.sc) with an argument (the receiver, argumentIndex 0, included)
// reachable, intraprocedurally, from a SOURCE of that method. SOURCES: the method's parameters; identifiers named
// `request` inside it; and (bounded request-accessor rule) a call inside it whose receiver chain is rooted at the
// identifier `request`, e.g. request.args.get(...), request.form[...]. No sink list. A per-method timeout or query error
// => included (fail-open), reported as timed_out / errored respectively.
import io.shiftleft.codepropertygraph.generated.nodes._
import scala.concurrent.{Await, Future}
import scala.concurrent.duration._
import scala.concurrent.ExecutionContext.Implicits.global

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
def ext(c: Call): Boolean = !c.callee.l.exists(m => !m.isExternal)

// Receiver chain: the base of a field/index access is its argument 1; the base of a method call is its receiver
// (argument 0); other operators and calls without argument 0 (plain function calls such as helper(request)) end the chain.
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
val files: Set[String] = Set(__FILES__)

def head(m: Method): String =
  s""""file":${q(m.filename)},"method":${q(m.name)},"start":${m.lineNumber.map(_.toInt).getOrElse(-1)},"end":${m.lineNumberEnd.map(_.toInt).getOrElse(-1)}"""

def evalMethod(m: Method): Option[String] = {
  val calls = m.ast.isCall.l.filter(c => c.method == m && !c.name.startsWith("<") && ext(c))  // not nested methods
  if (calls.isEmpty) return None
  // pysrc2cpg propagates no flow out of a module-level `request` identifier, so the accessor call itself is a source
  val req = m.ast.isIdentifier.name("request").filter(_.method == m).l
  val accessors = m.ast.isCall.filter(_.method == m).l.filter(c => base(c).exists(rootedAtRequest))
  val srcs: List[CfgNode] = (m.parameter.l ++ req ++ accessors).distinct
  if (srcs.isEmpty) return None
  val argOf: Map[Long, Call] = calls.flatMap(c => c.argument.l.map(a => a.id -> c)).toMap  // receiver included
  if (argOf.isEmpty) return None
  val sinks = calls.flatMap(_.argument.l)
  val hit = sinks.reachableByFlows(srcs.iterator).l
    .filter(_.elements.forall { case n: CfgNode => n.method == m; case _ => true })  // intraprocedural only
    .flatMap(_.elements.lastOption).flatMap(n => argOf.get(n.id)).distinct
  if (hit.isEmpty) None
  else Some(s"""{${head(m)},"calls":[${hit.sortBy(c => (c.lineNumber.map(_.toInt).getOrElse(-1), c.code)).map(c => q(c.code)).distinct.mkString(",")}],"timed_out":false,"errored":false}""")
}

val methods = cpg.method.filter(m => files.contains(m.filename)).filterNot(_.isExternal)
  .filter(_.name.matches("^[A-Za-z_][A-Za-z0-9_]*$")).l
  .sortBy(m => (m.filename, m.lineNumber.map(_.toInt).getOrElse(-1), m.name))
methods.foreach { m =>
  val line =
    try Await.result(Future(evalMethod(m)), __TIMEOUT__.seconds)
    catch {
      case e: java.util.concurrent.TimeoutException =>
        Some(s"""{${head(m)},"calls":[],"timed_out":true,"errored":false,"detail":${q(e.getClass.getSimpleName)}}""")
      case e: Throwable =>
        Some(s"""{${head(m)},"calls":[],"timed_out":false,"errored":true,"detail":${q(e.getClass.getSimpleName)}}""")
    }
  line.foreach(l => println("__PREFIX__" + l))
}
println("__PREFIX__" + s"""{"done":true,"n_methods":${methods.size}}""")
