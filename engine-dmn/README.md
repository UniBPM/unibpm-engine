
==================

Lightweight Execution Engine for DMN (Decision Model and Notation) written in Java.

<p>
  <a href="http://camunda.org/">Home</a> |
  <a href="http://camunda.org/community/forum.html">Forum</a> |
  <a href="https://app.camunda.com/jira/browse/CAM">Issues</a> |
</p>

The Decision Engine can be used seamlessly in combination with BPMN and CMMN or standalone.

## Standalone Usage

Add the DMN engine dependency to your project. Set `unibpm.engine.version` to
the release you use. [Maven integration guide](../docs/INTEGRATION.md)

```xml
<dependency>
  <groupId>com.unibpm.engine.dmn</groupId>
  <artifactId>unibpm-engine-dmn</artifactId>
  <version>${unibpm.engine.version}</version>
</dependency>
```

Now you can use the DMN engine inside your Java Code:

```java
public class DmnApp {

  public static void main(String[] args) {

    // configure and build the DMN engine
    DmnEngine dmnEngine = DmnEngineConfiguration.createDefaultDmnEngineConfiguration().buildEngine();

    // parse a decision
    DmnDecision decision = dmnEngine.parseDecision("orderDecision", "CheckOrder.dmn");

    Map<String, Object> data = new HashMap<String, Object>();
    data.put("status", "gold");
    data.put("sum", 354.12d);

    // evaluate a decision
    DmnDecisionTableResult result = dmnEngine.evaluateDecisionTable(decision, data);

  }

}
```

## Use DMN Engine for implementing a BPMN Business Rule Task

Add the UniBPM Engine dependency and H2 for the in-memory test.

```xml
<dependency>
  <groupId>com.unibpm.engine</groupId>
  <artifactId>unibpm-engine</artifactId>
  <version>${unibpm.engine.version}</version>
</dependency>
<dependency>
  <groupId>com.h2database</groupId>
  <artifactId>h2</artifactId>
  <version>2.4.240</version>
  <scope>test</scope>
</dependency>
```

Next, reference a DMN decision from a BPMN Business Rule Task:

```xml
<bpmn:businessRuleTask id="assignApprover"
  camunda:decisionRef="invoice-assign-approver"
  camunda:resultVariable="approverGroups"
  name="Assign Approver Group(s)">
</bpmn:businessRuleTask>
```
The `camunda:decisionRef` attribute references the id of the decision in the DMN file:

```xml
<dmn:decision id="invoice-assign-approver" name="Assign Approver">
  ...
</dmn:decision>
```

Now you can start the BPMN process inside your application:

```java
public class App {

  public static void main(String[] args) {

    ProcessEngine processEngine = ProcessEngineConfiguration.createStandaloneInMemProcessEngineConfiguration()
      .buildProcessEngine();

    try {
      processEngine.getRepositoryService()
        .createDeployment()
        .name("invoice deployment")
        .addClasspathResource("invoice.bpmn")
        .addClasspathResource("assign-approver-groups.dmn")
        .deploy();

      processEngine.getRuntimeService()
        .startProcessInstanceByKey("invoice", createVariables()
            .putValue("invoceNumber", "2323"));
    }
    finally {
      processEngine.close();
    }
  }
}
```
