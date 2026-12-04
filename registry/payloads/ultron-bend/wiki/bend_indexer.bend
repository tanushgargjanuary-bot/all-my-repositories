# Bend parallel knowledge-base word/token counter for ULTRON's wiki/
# Run with: bend run-c wiki/bend_indexer.bend

type Tree:
  Node { ~left: Tree, ~right: Tree }
  Leaf { value: u24 }

def sum_tree(tree: Tree) -> u24:
  fold tree:
    case Tree/Node:
      return tree.left + tree.right
    case Tree/Leaf:
      return tree.value

def main() -> u24:
  tree = Tree/Node {
    left: Tree/Leaf { value: 1 },
    right: Tree/Leaf { value: 2 }
  }
  return sum_tree(tree)
